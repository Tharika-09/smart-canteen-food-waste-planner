from datetime import date, datetime
from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="staff")


class Item(Base):
    __tablename__ = "items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    unit_cost: Mapped[float] = mapped_column(Float, default=2.0)
    selling_price: Mapped[float] = mapped_column(Float, default=5.0)
    shelf_life_hours: Mapped[float] = mapped_column(Float, default=6.0)
    shortage_penalty: Mapped[float] = mapped_column(Float, default=1.0)
    disposal_cost: Mapped[float] = mapped_column(Float, default=0.5)
    max_prep: Mapped[int] = mapped_column(Integer, default=300)
    cost_version: Mapped[int] = mapped_column(Integer, default=1)


class RawLog(Base):
    __tablename__ = "raw_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    service_date: Mapped[date] = mapped_column(Date)
    meal_slot: Mapped[str] = mapped_column(String(30))
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    units_prepared: Mapped[int] = mapped_column(Integer)
    units_sold: Mapped[int] = mapped_column(Integer)
    leftover_units: Mapped[int] = mapped_column(Integer)
    price_band: Mapped[str] = mapped_column(String(30), default="regular")
    event_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    day_type: Mapped[str] = mapped_column(String(30), default="weekday")
    stockout_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    stockout_time: Mapped[str | None] = mapped_column(String(20), nullable=True)
    disposal_units: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    data_origin: Mapped[str] = mapped_column(String(30), default="manual_log")
    explanation: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CleanLog(Base):
    __tablename__ = "clean_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    raw_log_id: Mapped[int] = mapped_column(ForeignKey("raw_logs.id"), unique=True)
    service_date: Mapped[date] = mapped_column(Date)
    meal_slot: Mapped[str] = mapped_column(String(30))
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    units_prepared: Mapped[int] = mapped_column(Integer)
    units_sold: Mapped[int] = mapped_column(Integer)
    leftover_units: Mapped[int] = mapped_column(Integer)
    event_flag: Mapped[bool] = mapped_column(Boolean)
    day_type: Mapped[str] = mapped_column(String(30))
    stockout_flag: Mapped[bool] = mapped_column(Boolean)
    disposal_units: Mapped[int] = mapped_column(Integer)
    data_origin: Mapped[str] = mapped_column(String(30))


class CleaningLog(Base):
    __tablename__ = "cleaning_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    raw_log_id: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(80))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CampusEvent(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_date: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="planned")
    reason: Mapped[str] = mapped_column(Text, default="")


class Override(Base):
    __tablename__ = "overrides"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    service_date: Mapped[date] = mapped_column(Date)
    model_quantity: Mapped[int] = mapped_column(Integer)
    chosen_quantity: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    username: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ScenarioEvidence(Base):
    __tablename__ = "scenario_evidence"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scenario: Mapped[str] = mapped_column(String(40))
    inputs: Mapped[str] = mapped_column(Text)
    outputs: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    model_name: Mapped[str] = mapped_column(String(100))
    artifact_path: Mapped[str] = mapped_column(Text, default="")
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AcceptanceRun(Base):
    __tablename__ = "acceptance_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    passed: Mapped[bool] = mapped_column(Boolean)
    output: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ExcludedRawLog(Base):
    __tablename__ = "excluded_raw_logs"
    raw_log_id: Mapped[int] = mapped_column(ForeignKey("raw_logs.id"), primary_key=True)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CostSheetVersion(Base):
    __tablename__ = "cost_sheet_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    version: Mapped[int] = mapped_column(Integer)
    snapshot_json: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
