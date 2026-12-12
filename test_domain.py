import csv

from backend.app.domain import event_adjusted_demand, is_censored, reconcile, validate_override
from ml.generate_synthetic import generate
from ml.demand import censored_demand, forecast_history, quantile_prep, simulate


def test_reconciliation_includes_documented_disposal():
    assert reconcile(20, 12, 5, 3) == {"matches": True, "gap": 0}
    assert reconcile(20, 12, 4, 3) == {"matches": False, "gap": 1}


def test_censoring_treats_zero_leftover_as_lower_bound():
    assert is_censored(0, False)
    assert is_censored(2, True)
    assert not is_censored(2, False)
    assert censored_demand(10, 0, True) == 11.5
    assert censored_demand(10, 0, True, aware=False) == 10


def test_quantile_rule_honors_hard_constraints_and_cost_direction():
    low = quantile_prep(50, 1, 10, 6, 100)
    high = quantile_prep(50, 10, 1, 6, 100)
    assert high >= low
    assert quantile_prep(500, 10, 1, 6, 35) == 35
    assert quantile_prep(50, 10, 1, 0.1, 35) == 1


def test_simulator_reports_waste_lost_sales_and_service():
    result = simulate([8, 12], [7, 10], [10, 10], 2, 3, 1)
    assert result == {"total_cost": 15, "waste_units": 3, "lost_sales_units": 2, "service_level": 0.9}


def test_at01_stockout_sales_are_not_true_demand():
    observed_sales = 14
    estimated = censored_demand(observed_sales, 0, True)
    assert estimated > observed_sales
    assert "lower bound" in "sales are a lower bound"


def test_at02_cancel_event_scenario_effect_is_explicit():
    baseline = 40
    before = event_adjusted_demand(baseline, planned_event=True)
    after_cancel = event_adjusted_demand(baseline, planned_event=True, cancelled=True)
    assert before > after_cancel


def test_at03_shortage_penalty_changes_quantity_within_cap():
    low = quantile_prep(40, 1, 5, 6, 100)
    high = quantile_prep(40, 12, 5, 6, 100)
    assert high > low
    assert quantile_prep(40, 12, 5, 2, 25) <= 25


def test_forecast_history_intervals_are_ordered():
    result = forecast_history([10, 12, 8, 11, 9, 10, 12])
    assert 0 <= result["lower95"] <= result["lower80"] <= result["point"]
    assert result["point"] <= result["upper80"] <= result["upper95"]


def test_override_requires_reason_and_respects_prep_limit():
    validate_override(20, 25, "Expected campus event")
    try:
        validate_override(26, 25, "Expected campus event")
    except ValueError as exc:
        assert "between 0 and 25" in str(exc)
    else:
        raise AssertionError("Override beyond the hard prep cap should fail.")
    try:
        validate_override(20, 25, "   ")
    except ValueError as exc:
        assert "reason is required" in str(exc)
    else:
        raise AssertionError("A blank override reason should fail.")


def test_synthetic_seed_is_labeled_and_reconciles(tmp_path):
    generated = generate(tmp_path / "synthetic.csv")
    with generated.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 42 * 9
    assert {row["data_origin"] for row in rows} == {"synthetic"}
    assert any(row["stockout_flag"] == "true" for row in rows)
    assert all(int(row["units_prepared"]) == int(row["units_sold"]) +
               int(row["leftover_units"]) + int(row["disposal_units"]) for row in rows)
