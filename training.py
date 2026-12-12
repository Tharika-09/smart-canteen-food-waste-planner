"""Chronological model comparison and versioned artifact helpers."""
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from joblib import dump, load
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import PoissonRegressor, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error


def _features(item_id, service_date, event_flag, history):
    previous = history.get(item_id, [])
    recent7 = previous[-7:]
    recent14 = previous[-14:]
    return [item_id, service_date.weekday(), int(service_date.weekday() >= 5), int(event_flag),
            float(np.mean(recent7)) if recent7 else 0.0,
            float(np.mean(recent14)) if recent14 else 0.0]


def _metrics(actual, predicted):
    actual = np.asarray(actual, dtype=float)
    predicted = np.maximum(0, np.asarray(predicted, dtype=float))
    errors = predicted - actual
    scale = float(np.sum(np.abs(actual)))
    spread = float(np.std(errors))
    return {
        "MAE": round(float(mean_absolute_error(actual, predicted)), 3),
        "RMSE": round(float(np.sqrt(mean_squared_error(actual, predicted))), 3),
        "WAPE": round(float(np.sum(np.abs(errors)) / scale), 4) if scale else 0.0,
        "bias": round(float(np.mean(errors)), 3),
        "interval_coverage": round(float(np.mean(np.abs(errors) <= 1.282 * spread)), 3) if spread else 1.0,
    }


def train_candidates(records: list[dict], output_dir: Path) -> dict:
    ordered = sorted(records, key=lambda row: (row["service_date"], row["item_id"]))
    histories = {}
    last_week_by_item = {}
    examples = []
    for row in ordered:
        features = _features(row["item_id"], row["service_date"], row["event_flag"], histories)
        weekday = row["service_date"].weekday()
        key = (row["item_id"], weekday)
        examples.append({**row, "features": features, "same_weekday_last_week": last_week_by_item.get(key, 0.0)})
        histories.setdefault(row["item_id"], []).append(float(row["demand"]))
        last_week_by_item[key] = float(row["demand"])
    dates = sorted({row["service_date"] for row in examples})
    if len(dates) < 10:
        raise ValueError("At least 10 distinct service dates are needed to create time-ordered splits.")
    train_end = max(1, int(len(dates) * .6))
    validation_end = max(train_end + 1, int(len(dates) * .8))
    validation_end = min(validation_end, len(dates) - 1)
    train_dates, validation_dates, holdout_dates = set(dates[:train_end]), set(dates[train_end:validation_end]), set(dates[validation_end:])
    train = [row for row in examples if row["service_date"] in train_dates]
    validation = [row for row in examples if row["service_date"] in validation_dates]
    holdout = [row for row in examples if row["service_date"] in holdout_dates]
    if not train or not validation or not holdout:
        raise ValueError("The chronological split needs more service records in each period.")

    candidates = {
        "Ridge": Ridge(alpha=1.0),
        "Poisson regression": PoissonRegressor(alpha=0.1, max_iter=500),
        "Gradient boosting": GradientBoostingRegressor(random_state=42, n_estimators=100, max_depth=2),
        "Quantile Gradient Boosting · q80": GradientBoostingRegressor(
            loss="quantile", alpha=0.8, random_state=42, n_estimators=100, max_depth=2
        ),
    }
    x_train = np.asarray([row["features"] for row in train])
    y_train = np.asarray([row["demand"] for row in train], dtype=float)
    x_validation = np.asarray([row["features"] for row in validation])
    y_validation = np.asarray([row["demand"] for row in validation], dtype=float)
    fitted = []
    for name, model in candidates.items():
        model.fit(x_train, y_train)
        fitted.append((name, model, _metrics(y_validation, model.predict(x_validation))["MAE"]))
    chosen_name, _, _ = min(fitted, key=lambda result: result[2])
    final_model = candidates[chosen_name]
    final_rows = train + validation
    final_model.fit(np.asarray([row["features"] for row in final_rows]),
                    np.asarray([row["demand"] for row in final_rows], dtype=float))

    holdout_actual = [row["demand"] for row in holdout]
    holdout_predictions = [max(0.0, float(value)) for value in final_model.predict(
        np.asarray([row["features"] for row in holdout]))]
    metrics = _metrics(holdout_actual, holdout_predictions)
    per_item = {}
    errors = []
    for row, prediction in zip(holdout, holdout_predictions):
        error = prediction - row["demand"]
        per_item.setdefault(str(row["item_id"]), []).append(error)
        errors.append({"date": row["service_date"].isoformat(), "item_id": row["item_id"],
                       "actual": round(row["demand"], 2), "predicted": round(prediction, 2),
                       "absolute_error": round(abs(error), 2)})
    metrics["per_item_mae"] = {
        item: round(float(np.mean(np.abs(values))), 3) for item, values in per_item.items()
    }
    metrics["worst_errors"] = sorted(errors, key=lambda row: row["absolute_error"], reverse=True)[:3]
    version = "model-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact = output_dir / f"{version}.joblib"
    dump(final_model, artifact)

    experiments = []
    for name, model, validation_mae in fitted:
        experiments.append({"name": name, "version": version if name == chosen_name else None,
                            "validation_mae": round(validation_mae, 3), "seed": 42,
                            "validation": "chronological 20%", "selected": name == chosen_name})
    for label, rows, position in (
        ("Seasonal naive · same weekday last week", validation, "seasonal"),
        ("Rolling mean 7-day baseline", validation, 4),
        ("Rolling mean 14-day baseline", validation, 5),
    ):
        experiments.append({"name": label, "validation": "chronological 20%", "seed": 42,
                            **_baseline_metrics(rows, position)})
    for label, rows, position in (
        ("Seasonal naive · same weekday last week", holdout, "seasonal"),
        ("Rolling mean 7-day baseline", holdout, 4),
        ("Rolling mean 14-day baseline", holdout, 5),
    ):
        experiments.append({"name": label, "validation": "untouched chronological holdout",
                            "seed": 42, "holdout": True, **_baseline_metrics(rows, position)})
    return {"version": version, "model_name": chosen_name, "artifact_path": str(artifact),
            "metrics": metrics, "experiments": experiments, "train_rows": len(train),
            "validation_rows": len(validation), "holdout_rows": len(holdout)}


def _baseline_metrics(rows, position):
    actual = [row["demand"] for row in rows]
    predicted = [row["same_weekday_last_week"] if position == "seasonal"
                 else row["features"][position] for row in rows]
    return _metrics(actual, predicted)


def predict_artifact(path: str, item_id: int, service_date, event_flag: bool, history: list[float]) -> float:
    model = load(path)
    return max(0.0, float(model.predict(np.asarray([_features(
        item_id, service_date, event_flag, {item_id: history}
    )]))[0]))
