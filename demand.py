"""Transparent demand planning rules and lightweight forecast helpers."""
import math

MODEL_VERSION = "baseline-v1"


def censored_demand(sold: int, leftover: int, stockout: bool, aware: bool = True) -> float:
    """Sales on a sell-out day are only a lower bound, never a full demand label."""
    if not aware or (leftover > 0 and not stockout):
        return float(sold)
    # A conservative 15% uplift is explicit and intentionally modest without
    # intraday stock-out duration data; callers can compare against exclusion.
    return float(sold) * 1.15


def quantile_prep(demand: float, shortage_cost: float, waste_cost: float,
                  shelf_life_hours: float, max_prep: int) -> int:
    if shortage_cost < 0 or waste_cost < 0:
        raise ValueError("Cost assumptions cannot be negative.")
    if shelf_life_hours <= 0 or max_prep < 0:
        raise ValueError("Shelf life and prep limit must be positive.")
    critical_ratio = shortage_cost / (shortage_cost + waste_cost) if shortage_cost + waste_cost else 0.5
    selected_quantile = max(0.0, min(1.0, critical_ratio))
    # A basic normal approximation around the point forecast.
    predicted = max(0.0, demand + 0.52 * math.sqrt(max(demand, 1.0)) * _normal_score(selected_quantile))
    # Scale the configured prep ceiling by the usable shelf-life fraction of a
    # six-hour service; this is a planning cap, not a food-safety assessment.
    shelf_life_cap = math.ceil(max_prep * min(shelf_life_hours / 6.0, 1.0))
    return min(max_prep, shelf_life_cap, max(0, int(math.ceil(predicted))))


def _normal_score(q: float) -> float:
    # Fixed quantile landmarks avoid an extra runtime dependency.
    points = [(0.0, -3.09), (0.05, -1.645), (0.1, -1.282), (0.2, -0.842),
              (0.5, 0.0), (0.8, 0.842), (0.9, 1.282), (0.95, 1.645), (1.0, 3.09)]
    for (q0, z0), (q1, z1) in zip(points, points[1:]):
        if q0 <= q <= q1:
            return z0 + (z1 - z0) * (q - q0) / (q1 - q0)
    return 0.0


def forecast_history(sales: list[float], aware: bool = True) -> dict:
    values = [float(value) for value in (sales[-14:] or [0.0])]
    recent = values[-7:]
    point = sum(recent) / len(recent)
    spread = math.sqrt(sum((value - point) ** 2 for value in values) / len(values))
    return {
        "point": round(point, 1),
        "lower80": round(max(0, point - 1.282 * spread), 1),
        "upper80": round(point + 1.282 * spread, 1),
        "lower95": round(max(0, point - 1.96 * spread), 1),
        "upper95": round(point + 1.96 * spread, 1),
        "model_version": MODEL_VERSION,
        "censoring_aware": aware,
    }


def simulate(prepared: list[int], sold: list[int], demand: list[int],
             unit_cost: float, shortage_penalty: float, waste_cost: float) -> dict:
    waste = sum(max(p - s, 0) for p, s in zip(prepared, sold))
    lost = sum(max(d - p, 0) for p, d in zip(prepared, demand))
    total_demand = sum(demand)
    cost = waste * (unit_cost + waste_cost) + lost * shortage_penalty
    return {"total_cost": round(cost, 2), "waste_units": waste, "lost_sales_units": lost,
            "service_level": round((total_demand - lost) / total_demand, 3) if total_demand else 1.0}
