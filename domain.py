from datetime import date
from ml.demand import censored_demand


def reconcile(prepared: int, sold: int, leftover: int, disposal: int = 0) -> dict:
    if min(prepared, sold, leftover, disposal) < 0:
        raise ValueError("Unit counts cannot be negative.")
    gap = prepared - sold - leftover - disposal
    return {"matches": gap == 0, "gap": gap}


def is_censored(leftover: int, stockout: bool) -> bool:
    return leftover == 0 or stockout


def event_adjusted_demand(point: float, planned_event: bool, cancelled: bool = False) -> float:
    return point * 1.12 if planned_event and not cancelled else point


def validate_override(quantity: int, max_prep: int, reason: str) -> None:
    if quantity < 0 or quantity > max_prep:
        raise ValueError(f"Chosen quantity must be between 0 and {max_prep}.")
    if not reason.strip():
        raise ValueError("A reason is required for a manager override.")


__all__ = ["reconcile", "is_censored", "censored_demand", "event_adjusted_demand", "validate_override"]
