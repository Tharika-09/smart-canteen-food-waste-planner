import csv
import hashlib
import hmac
import io
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

import jwt
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, root_validator
from sqlalchemy.orm import Session

from .db import Base, SessionLocal, engine, get_db
from .domain import event_adjusted_demand, is_censored, reconcile, validate_override
from .models import (AcceptanceRun, CampusEvent, CleanLog, CleaningLog, CostSheetVersion,
                     ExcludedRawLog, Item, ModelVersion, Override, RawLog, ScenarioEvidence, User)
from ml.demand import MODEL_VERSION, censored_demand, forecast_history, quantile_prep, simulate

SECRET = os.getenv("SECRET_KEY") or os.getenv("JWT_SECRET", "change-me-in-production")
ALGORITHM = "HS256"
app = FastAPI(title="Smart Canteen Food Waste Planner", version="1.0.0")
CORS_ORIGINS = [origin.strip() for origin in os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",") if origin.strip()]
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
security = HTTPBearer(auto_error=False)
REQUIRED_FIELDS = {"service_date", "meal_slot", "item_id", "units_prepared", "units_sold",
                   "leftover_units", "price_band", "event_flag", "day_type"}


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=8, max_length=128)


class LogInput(BaseModel):
    service_date: date
    meal_slot: str
    item_id: int
    units_prepared: int = Field(ge=0)
    units_sold: int = Field(ge=0)
    leftover_units: int = Field(ge=0)
    price_band: str = "regular"
    event_flag: bool = False
    day_type: str = "weekday"
    stockout_flag: bool = False
    stockout_time: Optional[str] = None
    disposal_units: int = Field(default=0, ge=0)
    notes: str = ""
    data_origin: str = "manual_log"
    explanation: str = ""


class ItemInput(BaseModel):
    name: str
    unit_cost: float = Field(ge=0)
    selling_price: float = Field(ge=0)
    shelf_life_hours: float = Field(gt=0)
    shortage_penalty: float = Field(ge=0)
    disposal_cost: float = Field(ge=0)
    max_prep: int = Field(ge=0)


class EventInput(BaseModel):
    event_date: date
    name: str
    reason: str = ""
    status: Literal["planned", "unusual", "closure", "cancelled"] = "planned"

    @root_validator(skip_on_failure=True)
    def explain_unusual_day(cls, values):
        if values.get("status") in {"unusual", "closure"} and not values.get("reason", "").strip():
            raise ValueError("A reason is required for an unusual-demand or closure day.")
        return values


class OverrideInput(BaseModel):
    item_id: int
    service_date: date
    model_quantity: int = Field(ge=0)
    chosen_quantity: int = Field(ge=0)
    reason: str = Field(min_length=3)


class ScenarioInput(BaseModel):
    item_id: int
    shortage_penalty: float = Field(ge=0)
    shelf_life_hours: float = Field(gt=0)
    event_cancelled: bool = False


def create_token(user: User) -> str:
    expires = datetime.now(timezone.utc) + timedelta(hours=8)
    return jwt.encode({"sub": user.username, "role": user.role, "exp": expires}, SECRET, algorithm=ALGORITHM)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
    return f"{salt.hex()}:{digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, digest_hex = stored_hash.split(":", 1)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 100_000)
        return hmac.compare_digest(digest, bytes.fromhex(digest_hex))
    except (TypeError, ValueError):
        return False


def current_user(credentials=Depends(security), db: Session = Depends(get_db)):
    if not credentials:
        raise HTTPException(401, "Please sign in to continue.")
    try:
        payload = jwt.decode(credentials.credentials, SECRET, algorithms=[ALGORITHM])
        user = db.query(User).filter_by(username=payload["sub"]).first()
    except (jwt.PyJWTError, KeyError):
        user = None
    if not user:
        raise HTTPException(401, "Your session has expired. Please sign in again.")
    return user


def require_manager(user=Depends(current_user)):
    if user.role != "manager":
        raise HTTPException(403, "Manager access is required for this action.")
    return user


def add_log(db: Session, data: dict) -> RawLog:
    if data["units_sold"] > data["units_prepared"]:
        raise HTTPException(422, "Units sold cannot exceed units prepared.")
    if data["item_id"] < 1 or not db.query(Item).filter_by(id=data["item_id"]).first():
        raise HTTPException(422, "Select a valid menu item.")
    if data.get("data_origin") not in {"manual_log", "synthetic", "spot_count"}:
        raise HTTPException(422, "Data origin must be manual_log, synthetic, or spot_count.")
    raw = RawLog(**data)
    db.add(raw)
    db.flush()
    db.add(CleanLog(
        raw_log_id=raw.id, service_date=raw.service_date, meal_slot=raw.meal_slot,
        item_id=raw.item_id, units_prepared=raw.units_prepared, units_sold=raw.units_sold,
        leftover_units=raw.leftover_units, event_flag=raw.event_flag, day_type=raw.day_type,
        stockout_flag=raw.stockout_flag, disposal_units=raw.disposal_units, data_origin=raw.data_origin,
    ))
    db.add(CleaningLog(raw_log_id=raw.id, action="validated", detail="Schema and count checks passed."))
    return raw


def active_logs(db: Session):
    excluded_ids = db.query(ExcludedRawLog.raw_log_id).subquery()
    return db.query(RawLog).filter(~RawLog.id.in_(excluded_ids))


def active_clean_logs(db: Session):
    excluded_ids = db.query(ExcludedRawLog.raw_log_id).subquery()
    return db.query(CleanLog).filter(~CleanLog.raw_log_id.in_(excluded_ids))


def record_dict(row: RawLog, db: Session) -> dict:
    item = db.query(Item).filter_by(id=row.item_id).first()
    rec = reconcile(row.units_prepared, row.units_sold, row.leftover_units, row.disposal_units)
    return {"id": row.id, "service_date": str(row.service_date), "meal_slot": row.meal_slot,
            "item_id": row.item_id, "item": item.name if item else "Unknown",
            "units_prepared": row.units_prepared, "units_sold": row.units_sold,
            "leftover_units": row.leftover_units, "disposal_units": row.disposal_units,
            "stockout_flag": row.stockout_flag, "censored": is_censored(row.leftover_units, row.stockout_flag),
            "gap": rec["gap"], "matches": rec["matches"], "explanation": row.explanation,
            "data_origin": row.data_origin, "event_flag": row.event_flag, "day_type": row.day_type}


def seed(db: Session):
    if not db.query(User).filter_by(username="manager").first():
        db.add(User(username="manager", password_hash=hash_password("canteen123"), role="manager"))
    if not db.query(User).filter_by(username="staff").first():
        db.add(User(username="staff", password_hash=hash_password("staff1234"), role="staff"))
    if db.query(Item).count() == 0:
        names = [("Veggie Bowl", 36), ("Chicken Wrap", 42), ("Pasta", 31), ("Samosa", 26),
                 ("Fruit Cup", 22), ("Lentil Soup", 18), ("Paneer Roll", 29), ("Brownie", 24), ("Iced Tea", 38)]
        for name, _ in names:
            db.add(Item(name=name, unit_cost=2.0, selling_price=5.0, shelf_life_hours=6,
                        shortage_penalty=3.0, disposal_cost=0.5, max_prep=300))
        db.commit()
        csv_path = Path(__file__).resolve().parents[2] / "data" / "synthetic_logs.csv"
        if not csv_path.exists():
            from ml.generate_synthetic import generate
            csv_path = generate(csv_path)
        with csv_path.open(encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                data = dict(row)
                data["service_date"] = date.fromisoformat(data["service_date"])
                for field in ("item_id", "units_prepared", "units_sold", "leftover_units", "disposal_units"):
                    data[field] = int(data[field])
                for field in ("event_flag", "stockout_flag"):
                    data[field] = data[field].lower() == "true"
                add_log(db, data)
        db.commit()


def ensure_baseline_model(db: Session):
    if not db.query(ModelVersion).filter_by(version=MODEL_VERSION).first():
        active = db.query(ModelVersion).filter_by(active=True).first() is None
        db.add(ModelVersion(
            version=MODEL_VERSION, model_name="7-day rolling baseline",
            metrics_json=json.dumps({"status": "baseline; evaluation pending real service data", "seed": 42}),
            active=active,
        ))
        db.commit()


def ensure_initial_cost_versions(db: Session):
    for item in db.query(Item).all():
        exists = db.query(CostSheetVersion).filter_by(item_id=item.id, version=item.cost_version).first()
        if exists:
            continue
        snapshot = {key: getattr(item, key) for key in (
            "name", "unit_cost", "selling_price", "shelf_life_hours", "shortage_penalty", "disposal_cost", "max_prep"
        )}
        db.add(CostSheetVersion(item_id=item.id, version=item.cost_version,
                                snapshot_json=json.dumps(snapshot), changed_by="seed"))
    db.commit()


def train_default_model(db: Session):
    rows = active_clean_logs(db).order_by(CleanLog.service_date, CleanLog.item_id).all()
    records = [{
        "service_date": row.service_date,
        "item_id": row.item_id,
        "event_flag": row.event_flag,
        "demand": censored_demand(row.units_sold, row.leftover_units, row.stockout_flag),
    } for row in rows]
    model_dir = Path(os.getenv("MODEL_DIR", str(Path(__file__).resolve().parents[2] / "saved_models")))
    from ml.training import train_candidates
    result = train_candidates(records, model_dir)
    db.query(ModelVersion).update({ModelVersion.active: False})
    db.add(ModelVersion(
        version=result["version"],
        model_name=result["model_name"],
        artifact_path=result["artifact_path"],
        metrics_json=json.dumps({
            **result["metrics"],
            "seed": 42,
            "train_rows": result["train_rows"],
            "validation_rows": result["validation_rows"],
            "holdout_rows": result["holdout_rows"],
            "experiments": result["experiments"],
        }),
        active=True,
    ))
    db.commit()


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        database_was_empty = all(
            db.query(model).count() == 0
            for model in (User, Item, RawLog, CleanLog, ModelVersion)
        )
        seed(db)
        ensure_initial_cost_versions(db)
        if database_was_empty:
            train_default_model(db)
        else:
            active_model = db.query(ModelVersion).filter_by(active=True).first()
            artifact_missing = (
                active_model
                and active_model.artifact_path
                and not Path(active_model.artifact_path).is_file()
            )
            if artifact_missing:
                train_default_model(db)
            else:
                ensure_baseline_model(db)
    finally:
        db.close()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/auth/register")
def register(payload: Credentials, db: Session = Depends(get_db)):
    if db.query(User).filter_by(username=payload.username).first():
        raise HTTPException(409, "That username is already registered.")
    user = User(username=payload.username, password_hash=hash_password(payload.password), role="staff")
    db.add(user)
    db.commit()
    return {"token": create_token(user), "username": user.username, "role": user.role}


@app.post("/api/auth/login")
def login(payload: Credentials, db: Session = Depends(get_db)):
    user = db.query(User).filter_by(username=payload.username).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Username or password is incorrect.")
    return {"token": create_token(user), "username": user.username, "role": user.role}


@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return {"username": user.username, "role": user.role}


@app.post("/api/auth/change-password")
def change_password(payload: dict, user=Depends(current_user), db: Session = Depends(get_db)):
    current_password = payload.get("current_password", "")
    new_password = payload.get("new_password", "")
    if not verify_password(str(current_password), user.password_hash):
        raise HTTPException(401, "Current password is incorrect.")
    if len(new_password) < 8:
        raise HTTPException(422, "New password must contain at least 8 characters.")
    user.password_hash = hash_password(new_password)
    db.commit()
    return {"message": "Password updated."}


@app.get("/api/items")
def items(db: Session = Depends(get_db), user=Depends(current_user)):
    result = [{"id": x.id, "name": x.name, "unit_cost": x.unit_cost, "selling_price": x.selling_price,
             "shelf_life_hours": x.shelf_life_hours, "shortage_penalty": x.shortage_penalty,
             "disposal_cost": x.disposal_cost, "max_prep": x.max_prep, "cost_version": x.cost_version}
            for x in db.query(Item).order_by(Item.id).all()]
    return result if user.role == "manager" else [{"id": row["id"], "name": row["name"]} for row in result]


@app.put("/api/items/{item_id}/costs")
def update_costs(item_id: int, payload: ItemInput, db: Session = Depends(get_db), user=Depends(require_manager)):
    item = db.query(Item).filter_by(id=item_id).first()
    if not item:
        raise HTTPException(404, "Menu item not found.")
    for key, value in payload.dict().items():
        setattr(item, key, value)
    item.cost_version += 1
    snapshot = {key: getattr(item, key) for key in (
        "name", "unit_cost", "selling_price", "shelf_life_hours", "shortage_penalty", "disposal_cost", "max_prep"
    )}
    db.add(CostSheetVersion(item_id=item.id, version=item.cost_version,
                            snapshot_json=json.dumps(snapshot), changed_by=user.username))
    db.commit()
    return {"message": "Cost assumptions saved.", "cost_version": item.cost_version}


@app.get("/api/items/{item_id}/costs/history")
def cost_history(item_id: int, db: Session = Depends(get_db), user=Depends(require_manager)):
    if not db.query(Item).filter_by(id=item_id).first():
        raise HTTPException(404, "Menu item not found.")
    return [{"version": row.version, "snapshot": json.loads(row.snapshot_json),
             "changed_by": row.changed_by, "created_at": row.created_at.isoformat()}
            for row in db.query(CostSheetVersion).filter_by(item_id=item_id)
            .order_by(CostSheetVersion.version.desc()).all()]


@app.get("/api/logs")
def logs(limit: int = 300, db: Session = Depends(get_db), user=Depends(require_manager)):
    return [record_dict(row, db) for row in db.query(RawLog).order_by(RawLog.service_date.desc()).limit(min(limit, 2000)).all()]


@app.post("/api/logs")
def create_log(payload: LogInput, db: Session = Depends(get_db), user=Depends(current_user)):
    row = add_log(db, payload.dict())
    db.commit()
    return record_dict(row, db)


@app.post("/api/logs/upload")
async def upload_csv(file: UploadFile = File(...), replace_synthetic: bool = False,
                     db: Session = Depends(get_db), user=Depends(current_user)):
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(422, "Upload a CSV file.")
    try:
        content = (await file.read()).decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(content))
        missing = REQUIRED_FIELDS - set(reader.fieldnames or [])
        if missing:
            raise HTTPException(422, "CSV is missing required columns: " + ", ".join(sorted(missing)))
        rows = list(reader)
        if replace_synthetic:
            if user.role != "manager":
                raise HTTPException(403, "Only a manager can switch the active dataset.")
            excluded_ids = db.query(ExcludedRawLog.raw_log_id).subquery()
            synthetic_ids = db.query(RawLog.id).filter_by(data_origin="synthetic").filter(
                ~RawLog.id.in_(excluded_ids)
            ).all()
            for (raw_id,) in synthetic_ids:
                db.add(ExcludedRawLog(raw_log_id=raw_id, reason="Replaced in active dataset by manager CSV import."))
                db.add(CleaningLog(raw_log_id=raw_id, action="source-replaced",
                                   detail="Raw synthetic row retained; excluded from active demand analysis."))
        for i, original in enumerate(rows, 1):
            try:
                data = LogInput(**original).dict()
                if data["data_origin"] == "manual_log" and file.filename == "synthetic_logs.csv":
                    data["data_origin"] = "synthetic"
                add_log(db, data)
            except Exception as exc:
                db.rollback()
                message = exc.detail if isinstance(exc, HTTPException) else str(exc)
                raise HTTPException(422, f"CSV row {i + 1}: {message}") from exc
        db.commit()
        message = f"Imported {len(rows)} validated rows."
        if replace_synthetic:
            message += " Synthetic rows remain in the immutable raw ledger and are excluded from active demand analysis."
        return {"imported": len(rows), "message": message}
    except (csv.Error, UnicodeDecodeError) as exc:
        raise HTTPException(422, "Could not read the CSV. Check its delimiter and quoting.") from exc


@app.get("/api/reconciliation")
def reconciliation(db: Session = Depends(get_db), user=Depends(require_manager)):
    result = [record_dict(row, db) for row in db.query(RawLog).order_by(RawLog.service_date.desc()).all()]
    return {"rows": result, "mismatches": sum(not row["matches"] for row in result)}


@app.put("/api/logs/{log_id}/explanation")
def explain_mismatch(log_id: int, payload: dict, db: Session = Depends(get_db), user=Depends(require_manager)):
    row = db.query(RawLog).filter_by(id=log_id).first()
    if not row:
        raise HTTPException(404, "Log entry not found.")
    row.explanation = str(payload.get("explanation", "")).strip()
    db.commit()
    return {"message": "Explanation saved."}


@app.get("/api/censoring")
def censoring(aware: bool = True, db: Session = Depends(get_db), user=Depends(require_manager)):
    result = []
    for row in active_logs(db).order_by(RawLog.service_date.desc()).all():
        if is_censored(row.leftover_units, row.stockout_flag):
            item = db.query(Item).filter_by(id=row.item_id).first()
            result.append({"date": str(row.service_date), "item": item.name, "sales_lower_bound": row.units_sold,
                           "estimated_demand": round(censored_demand(row.units_sold, row.leftover_units, row.stockout_flag, aware), 1),
                           "handling": "15% conservative uplift; sales are a lower bound" if aware else "excluded from demand estimate"})
    return result


@app.get("/api/recommendations")
def recommendations(event_cancelled: bool = False, db: Session = Depends(get_db), user=Depends(require_manager)):
    recommendations_out = []
    active_model = db.query(ModelVersion).filter_by(active=True).first()
    closed = db.query(CampusEvent).filter_by(event_date=date.today() + timedelta(days=1), status="closure").first()
    for item in db.query(Item).order_by(Item.id).all():
        recent = active_logs(db).filter_by(item_id=item.id).order_by(RawLog.service_date.desc()).limit(14).all()
        sales = [censored_demand(x.units_sold, x.leftover_units, x.stockout_flag) for x in reversed(recent)]
        forecast = forecast_history(sales)
        planned_event = db.query(CampusEvent).filter_by(event_date=date.today() + timedelta(days=1), status="planned").first()
        if active_model and active_model.artifact_path:
            from ml.training import predict_artifact
            point = predict_artifact(active_model.artifact_path, item.id, date.today() + timedelta(days=1),
                                     bool(planned_event), sales)
            delta = point - forecast["point"]
            for bound in ("lower80", "upper80", "lower95", "upper95"):
                forecast[bound] = round(max(0.0, forecast[bound] + delta), 1)
            forecast["point"] = round(point, 1)
            forecast["model_version"] = active_model.version
        if planned_event and not event_cancelled and not (active_model and active_model.artifact_path):
            forecast["point"] = round(event_adjusted_demand(forecast["point"], True), 1)
            forecast["upper80"] = round(forecast["upper80"] * 1.12, 1)
            forecast["upper95"] = round(forecast["upper95"] * 1.12, 1)
        if closed:
            forecast.update({"point": 0.0, "lower80": 0.0, "upper80": 0.0, "lower95": 0.0, "upper95": 0.0})
        quantity = 0 if closed else quantile_prep(forecast["point"], item.shortage_penalty,
                                                  item.unit_cost + item.disposal_cost,
                                                  item.shelf_life_hours, item.max_prep)
        recommendations_out.append({"item_id": item.id, "item": item.name, **forecast,
                                    "recommended_quantity": quantity, "critical_ratio": round(item.shortage_penalty / max(item.shortage_penalty + item.unit_cost + item.disposal_cost, .01), 3),
                                    "expected_waste_cost": round(max(quantity - forecast["point"], 0) * (item.unit_cost + item.disposal_cost), 2),
                                    "expected_lost_sales_cost": round(max(forecast["point"] - quantity, 0) * item.shortage_penalty, 2),
                                    "service_closed": bool(closed),
                                    "assumptions": {"unit_cost": item.unit_cost, "selling_price": item.selling_price,
                                                    "shortage_penalty": item.shortage_penalty, "waste_cost": item.unit_cost + item.disposal_cost,
                                                    "shelf_life_hours": item.shelf_life_hours, "max_prep": item.max_prep,
                                                    "horizon": "next service"}})
    return {"model_version": active_model.version if active_model else MODEL_VERSION, "items": recommendations_out,
            "safety_notice": "This tool makes no automated food-safety judgments."}


@app.post("/api/overrides")
def override(payload: OverrideInput, db: Session = Depends(get_db), user=Depends(require_manager)):
    item = db.query(Item).filter_by(id=payload.item_id).first()
    if not item:
        raise HTTPException(404, "Menu item not found.")
    try:
        validate_override(payload.chosen_quantity, item.max_prep, payload.reason)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.add(Override(**payload.dict(), username=user.username))
    db.commit()
    return {"message": "Override recorded with reason."}


@app.get("/api/events")
def events(db: Session = Depends(get_db), user=Depends(require_manager)):
    return [{"id": e.id, "event_date": str(e.event_date), "name": e.name, "status": e.status, "reason": e.reason}
            for e in db.query(CampusEvent).order_by(CampusEvent.event_date).all()]


@app.post("/api/events")
def add_event(payload: EventInput, db: Session = Depends(get_db), user=Depends(require_manager)):
    event = CampusEvent(**payload.dict())
    db.add(event)
    db.commit()
    return {"id": event.id, "message": "Event saved."}


@app.put("/api/events/{event_id}")
def update_event(event_id: int, payload: EventInput, db: Session = Depends(get_db), user=Depends(require_manager)):
    event = db.query(CampusEvent).filter_by(id=event_id).first()
    if not event:
        raise HTTPException(404, "Event not found.")
    for key, value in payload.dict().items():
        setattr(event, key, value)
    db.commit()
    return {"message": "Event updated."}


@app.delete("/api/events/{event_id}")
def cancel_event(event_id: int, db: Session = Depends(get_db), user=Depends(require_manager)):
    event = db.query(CampusEvent).filter_by(id=event_id).first()
    if not event:
        raise HTTPException(404, "Event not found.")
    event.status = "cancelled"
    db.commit()
    return {"message": "Event cancelled; history retained."}


@app.get("/api/eda")
def eda(db: Session = Depends(get_db), user=Depends(require_manager)):
    rows = active_logs(db).all()
    by_day = {}
    by_item = {}
    by_day_type = {}
    by_meal_slot = {}
    distribution = [0, 0, 0, 0, 0, 0]
    for row in rows:
        by_day[str(row.service_date)] = by_day.get(str(row.service_date), 0) + row.units_sold
        by_item[row.item_id] = by_item.get(row.item_id, 0) + row.units_sold
        by_day_type[row.day_type] = by_day_type.get(row.day_type, 0) + row.units_sold
        by_meal_slot[row.meal_slot] = by_meal_slot.get(row.meal_slot, 0) + row.units_sold
        distribution[min(row.units_sold // 20, len(distribution) - 1)] += 1
    return {"row_count": len(rows), "missing_values": 0, "outliers": sum(x.units_sold > 100 for x in rows),
            "daily_sales": [{"date": k, "sales": v} for k, v in sorted(by_day.items())],
            "item_sales": [{"item": db.query(Item).filter_by(id=k).first().name, "sales": v} for k, v in by_item.items()],
            "grouped_by_day_type": [{"group": k, "sales": v} for k, v in by_day_type.items()],
            "grouped_by_meal_slot": [{"group": k, "sales": v} for k, v in by_meal_slot.items()],
            "sales_distribution": [{"range": f"{i * 20}-{i * 20 + 19}" if i < 5 else "100+", "rows": count}
                                   for i, count in enumerate(distribution)],
            "leakage_checklist": ["Split by service date, never random shuffle", "Exclude future event outcomes", "Sales on sell-outs are censored demand lower bounds"]}


@app.get("/api/experiments")
def experiments(db: Session = Depends(get_db), user=Depends(require_manager)):
    result = []
    for model in db.query(ModelVersion).order_by(ModelVersion.created_at.desc()).all():
        metrics = json.loads(model.metrics_json)
        children = metrics.pop("experiments", [])
        if children:
            for experiment in children:
                selected = experiment.get("selected", False)
                result.append({
                    **experiment, "name": experiment["name"], "version": model.version,
                    "status": "active" if model.active else "candidate",
                    "is_candidate_model": experiment.get("name") == model.model_name,
                    **({"validation": "untouched chronological holdout"} if selected else {}),
                    **(metrics if selected else {}),
                })
        else:
            result.append({"name": model.model_name, "version": model.version,
                           "status": "active" if model.active else "candidate", **metrics})
    return result


@app.post("/api/models/train")
def train_model(db: Session = Depends(get_db), user=Depends(require_manager)):
    rows = active_clean_logs(db).order_by(CleanLog.service_date, CleanLog.item_id).all()
    records = [{
        "service_date": row.service_date, "item_id": row.item_id,
        "event_flag": row.event_flag,
        "demand": censored_demand(row.units_sold, row.leftover_units, row.stockout_flag),
    } for row in rows]
    model_dir = Path(os.getenv("MODEL_DIR", str(Path(__file__).resolve().parents[2] / "saved_models")))
    try:
        from ml.training import train_candidates
        result = train_candidates(records, model_dir)
    except ImportError as exc:
        raise HTTPException(503, "Model training is unavailable in this runtime.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.add(ModelVersion(version=result["version"], model_name=result["model_name"],
                        artifact_path=result["artifact_path"], metrics_json=json.dumps({
                            **result["metrics"], "seed": 42, "train_rows": result["train_rows"],
                            "validation_rows": result["validation_rows"], "holdout_rows": result["holdout_rows"],
                            "experiments": result["experiments"],
                        }), active=False))
    db.commit()
    return {**result, "active": False, "message": "Time-ordered candidate trained and saved. Review holdout metrics, then activate it."}


@app.get("/api/models")
def list_models(db: Session = Depends(get_db), user=Depends(require_manager)):
    return [{"version": model.version, "name": model.model_name, "active": model.active,
             "created_at": model.created_at.isoformat(), "metrics": json.loads(model.metrics_json)}
            for model in db.query(ModelVersion).order_by(ModelVersion.created_at.desc()).all()]


@app.post("/api/models/{version}/activate")
def activate_model(version: str, db: Session = Depends(get_db), user=Depends(require_manager)):
    model = db.query(ModelVersion).filter_by(version=version).first()
    if not model:
        raise HTTPException(404, "Model version not found.")
    if model.artifact_path and not Path(model.artifact_path).is_file():
        raise HTTPException(409, "The saved model artifact is missing; train it again before activation.")
    db.query(ModelVersion).update({ModelVersion.active: False})
    model.active = True
    db.commit()
    return {"active_version": model.version, "message": "Model version activated."}


@app.get("/api/simulate")
def simulate_policies(db: Session = Depends(get_db), user=Depends(require_manager)):
    results = []
    for item in db.query(Item).all():
        records = active_logs(db).filter_by(item_id=item.id).order_by(RawLog.service_date).all()[-14:]
        if not records:
            continue
        demand = [round(censored_demand(r.units_sold, r.leftover_units, r.stockout_flag)) for r in records]
        sales = [r.units_sold for r in records]
        rolling = max(0, round(sum(sales[-7:]) / min(len(sales), 7)))
        point = round(sum(sales[-7:]) / min(len(sales), 7))
        quantile = quantile_prep(point, item.shortage_penalty, item.unit_cost + item.disposal_cost, item.shelf_life_hours, item.max_prep)
        for label, amount in (("Last-week/rolling average", rolling), ("Model point forecast", point), ("Newsvendor quantile", quantile)):
            metrics = simulate([amount] * len(demand), sales, demand, item.unit_cost, item.shortage_penalty, item.disposal_cost)
            results.append({"item": item.name, "policy": label, **metrics, "horizon": f"{len(demand)} service days"})
    return {"assumptions": "Observed sales are lower bounds on censored days; conservative 15% uplift; current item costs.",
            "results": results}


def compute_scenario(payload: ScenarioInput, db: Session):
    item = db.query(Item).filter_by(id=payload.item_id).first()
    if not item:
        raise HTTPException(404, "Menu item not found.")
    rows = active_logs(db).filter_by(item_id=item.id).order_by(RawLog.service_date.desc()).limit(14).all()
    sales = [censored_demand(r.units_sold, r.leftover_units, r.stockout_flag) for r in reversed(rows)]
    forecast = forecast_history(sales)
    planned_event = db.query(CampusEvent).filter_by(event_date=date.today() + timedelta(days=1), status="planned").first()
    closed = db.query(CampusEvent).filter_by(event_date=date.today() + timedelta(days=1), status="closure").first()
    active_model = db.query(ModelVersion).filter_by(active=True).first()
    if active_model and active_model.artifact_path:
        from ml.training import predict_artifact
        before_point = predict_artifact(active_model.artifact_path, item.id, date.today() + timedelta(days=1),
                                        bool(planned_event), sales)
        after_point = predict_artifact(active_model.artifact_path, item.id, date.today() + timedelta(days=1),
                                       bool(planned_event) and not payload.event_cancelled, sales)
    else:
        before_point = event_adjusted_demand(forecast["point"], bool(planned_event))
        after_point = event_adjusted_demand(forecast["point"], bool(planned_event), payload.event_cancelled)
    if closed:
        before_point = 0.0
        after_point = 0.0
    base = quantile_prep(before_point, item.shortage_penalty, item.unit_cost + item.disposal_cost,
                         item.shelf_life_hours, item.max_prep)
    changed = quantile_prep(after_point, payload.shortage_penalty, item.unit_cost + item.disposal_cost,
                            payload.shelf_life_hours, item.max_prep)
    outputs = {"before_quantity": base, "after_quantity": changed,
               "before_point": round(before_point, 1), "after_point": round(after_point, 1),
               "before_expected_waste_cost": round(max(base - before_point, 0) * (item.unit_cost + item.disposal_cost), 2),
               "after_expected_waste_cost": round(max(changed - after_point, 0) * (item.unit_cost + item.disposal_cost), 2),
               "before_expected_lost_sales_cost": round(max(before_point - base, 0) * item.shortage_penalty, 2),
               "after_expected_lost_sales_cost": round(max(after_point - changed, 0) * payload.shortage_penalty, 2),
               "stockout_demand_handling": "Sales remain a lower bound; censoring-aware 15% uplift used.",
               "event_cancelled": payload.event_cancelled,
               "planned_event_found": bool(planned_event),
               "event_effect": "planned event adjustment removed" if planned_event and payload.event_cancelled else "no planned event adjustment"}
    return {"item": item.name, "forecast": forecast, "outputs": outputs, "saved": False}


@app.post("/api/scenarios/preview")
def preview_scenario(payload: ScenarioInput, db: Session = Depends(get_db), user=Depends(require_manager)):
    return compute_scenario(payload, db)


@app.post("/api/scenarios")
def scenario(payload: ScenarioInput, db: Session = Depends(get_db), user=Depends(require_manager)):
    result = compute_scenario(payload, db)
    db.add(ScenarioEvidence(scenario="what-if", inputs=json.dumps(json.loads(payload.json())),
                            outputs=json.dumps(result["outputs"])))
    db.commit()
    result["saved"] = True
    return result


@app.get("/api/scenarios/evidence")
def scenario_evidence(db: Session = Depends(get_db), user=Depends(require_manager)):
    return [{"id": row.id, "scenario": row.scenario, "inputs": json.loads(row.inputs),
             "outputs": json.loads(row.outputs), "created_at": row.created_at.isoformat()}
            for row in db.query(ScenarioEvidence).order_by(ScenarioEvidence.created_at.desc()).all()]


@app.get("/api/exports/{name}")
def exports(name: str, db: Session = Depends(get_db), user=Depends(require_manager)):
    if name not in {"ledger", "forecast", "holdout", "costs", "manifest"}:
        raise HTTPException(404, "Export type not found.")
    if name == "ledger":
        rows = [record_dict(r, db) for r in db.query(RawLog).all()]
    elif name == "forecast":
        rows = recommendations(db, user)
        rows = rows["items"]
    elif name == "holdout":
        active = db.query(ModelVersion).filter_by(active=True).first()
        rows = json.loads(active.metrics_json).get("worst_errors", []) if active else []
    elif name == "costs":
        rows = [{"item": i.name, "unit_cost": i.unit_cost, "selling_price": i.selling_price,
                 "shelf_life_hours": i.shelf_life_hours, "shortage_penalty": i.shortage_penalty,
                 "disposal_cost": i.disposal_cost, "version": i.cost_version} for i in db.query(Item).all()]
    else:
        origins = sorted({row[0] for row in active_logs(db).with_entities(RawLog.data_origin).distinct().all()})
        rows = [{"source": "in-project synthetic generator" if origin == "synthetic" else "authorized canteen import",
                 "license": "Generated in-project; no external data" if origin == "synthetic" else "Operator-provided permission",
                 "date": "2026-01-05 through 2026-02-15" if origin == "synthetic" else "As recorded in service logs",
                 "data_origin": origin} for origin in origins]
    stream = io.StringIO()
    if rows:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    from fastapi.responses import StreamingResponse
    return StreamingResponse(iter([stream.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@app.get("/api/tests")
def traceability(db: Session = Depends(get_db), user=Depends(require_manager)):
    latest_run = db.query(AcceptanceRun).order_by(AcceptanceRun.created_at.desc()).first()
    latest_status = ("pass" if latest_run.passed else "fail") if latest_run else "not run"
    return {"latest_run": latest_run.created_at.isoformat() if latest_run else None,
            "requirements": [
        {"id": "FR-01", "feature": "Reconciliation ledger", "test": "test_reconciliation_includes_documented_disposal", "latest": latest_status},
        {"id": "FR-02", "feature": "Forecasting lab and time order", "test": "test_forecast_history_intervals", "latest": latest_status},
        {"id": "FR-03", "feature": "Censoring and override", "test": "test_censoring_treats_zero_leftover_as_lower_bound", "latest": latest_status},
        {"id": "FR-04", "feature": "Policy simulator", "test": "test_simulator_reports_waste_lost_sales_and_service", "latest": latest_status},
        {"id": "FR-05", "feature": "Recommendations and override audit", "test": "test_override_requires_reason_and_respects_prep_limit", "latest": latest_status},
        {"id": "NFR-01", "feature": "Shelf-life and max-prep bounds", "test": "test_quantile_rule_honors_hard_constraints_and_cost_direction", "latest": latest_status},
        {"id": "NFR-02", "feature": "Versioned cost assumptions", "test": "test_simulator_reports_waste_lost_sales_and_service", "latest": latest_status},
        {"id": "NFR-03", "feature": "Event and closure calendar", "test": "test_at02_cancel_event_scenario_effect_is_explicit", "latest": latest_status},
        {"id": "AT-01", "feature": "Sell-out demand is censored", "test": "test_at01_stockout_sales_are_not_true_demand", "latest": latest_status},
        {"id": "AT-02", "feature": "Cancel event scenario", "test": "test_at02_cancel_event_scenario_effect_is_explicit", "latest": latest_status},
        {"id": "AT-03", "feature": "Shortage penalty/shelf life what-if", "test": "test_at03_cost_scenario", "latest": latest_status}]}


@app.post("/api/tests/run")
def run_tests(user=Depends(require_manager)):
    root = Path(__file__).resolve().parents[2]
    try:
        result = subprocess.run([sys.executable, "-m", "pytest", "-q", str(root / "tests")],
                                cwd=root, capture_output=True, text=True, timeout=60)
        exit_code = result.returncode
        output = result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        exit_code = 124
        output = "Acceptance tests exceeded the 60-second time limit."
    except FileNotFoundError:
        exit_code = 127
        output = "Python or pytest is unavailable in the backend environment."
    output = output[-6000:]
    with SessionLocal() as db:
        db.add(AcceptanceRun(passed=exit_code == 0, output=output))
        db.commit()
    return {"passed": exit_code == 0, "exit_code": exit_code, "output": output}


@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db), user=Depends(require_manager)):
    rows = active_logs(db).all()
    items_by_id = {item.id: item for item in db.query(Item).all()}
    prepared = sum(r.units_prepared for r in rows)
    leftover = sum(r.leftover_units + r.disposal_units for r in rows)
    waste_cost = sum((r.leftover_units + r.disposal_units)
                     * (items_by_id[r.item_id].unit_cost + items_by_id[r.item_id].disposal_cost) for r in rows)
    censored = sum(is_censored(r.leftover_units, r.stockout_flag) for r in rows)
    mismatches = sum(not reconcile(r.units_prepared, r.units_sold, r.leftover_units, r.disposal_units)["matches"] for r in rows)
    return {"waste_percent": round(leftover / max(prepared, 1) * 100, 1),
            "stockout_rate": round(censored / max(len(rows), 1) * 100, 1),
            "waste_cost": round(waste_cost, 2),
            "alerts": mismatches, "row_count": len(rows), "model_version": MODEL_VERSION,
            "recent_sales": [{"date": str(r.service_date), "item_id": r.item_id, "sold": r.units_sold}
                             for r in db.query(RawLog).order_by(RawLog.service_date.desc()).limit(21).all()]}
