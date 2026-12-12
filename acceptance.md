# Acceptance and operational assumptions

| Requirement | Implementation | Automated evidence |
|---|---|---|
| FR-01 reconciliation | `/api/reconciliation`, immutable raw log, discrepancy explanation and CSV export | `test_reconciliation_includes_documented_disposal` |
| FR-02 forecasting | Chronological training/validation/holdout, baseline and scikit-learn candidates, saved model artifacts | `test_forecast_history_intervals` |
| FR-03 censoring and override | Sell-outs remain lower bounds; manager overrides require a reason and obey max prep | `test_censoring_treats_zero_leftover_as_lower_bound`, `test_override_requires_reason_and_respects_prep_limit` |
| FR-04 policy simulation | Rolling/last-week, model and newsvendor policies with cost, waste and service-level results | `test_simulator_reports_waste_lost_sales_and_service` |
| FR-05 recommendation policy | Cost-ratio quantity selection and audited manager override | `test_quantile_rule_honors_hard_constraints_and_cost_direction`, `test_override_requires_reason_and_respects_prep_limit` |
| NFR-01 constraints | Shelf-life-scaled cap and item max-prep cap are enforced before recommendations/overrides | `test_quantile_rule_honors_hard_constraints_and_cost_direction` |
| NFR-02 assumptions | Item cost sheet has durable, user-attributed snapshots by version | Simulator cost test; API history route `/api/items/{id}/costs/history` |
| NFR-03 calendar | Planned, unusual and closure entries; a next-service closure suppresses prep | Event create/update/cancel API; closure recommendation behavior is not covered by the current unit suite |
| AT-01 stock-out | `censored_demand` reports sales as a lower bound and applies an explicit conservative estimate | `test_at01_stockout_sales_are_not_true_demand` |
| AT-02 event cancellation | What-if preview compares planned-event demand before and after cancellation | `test_at02_cancel_event_scenario_effect_is_explicit` |
| AT-03 cost/shelf life | Live scenario preview recomputes quantities and waste/lost-sales trade-offs; saving evidence is explicit | `test_at03_shortage_penalty_changes_quantity_within_cap` |

## Assumptions

- The baseline's sell-out uplift is 15%; it is a transparent fallback, not an inferred true demand value.
- Shelf-life capacity is scaled against a six-hour reference service and the manager-configured maximum prep. It is an operational planning limit, not a food-safety assessment.
- Synthetic data is never labeled observed. Replacing the active synthetic source excludes synthetic rows from analysis without deleting their raw audit records.
- Training uses a deterministic seed and chronological 60/20/20 date split. Small or uneven real datasets may be rejected by the training endpoint until they contain enough distinct service dates.
- Savings and cost figures are estimates based on the displayed cost-sheet assumptions and horizon, not guarantees.
