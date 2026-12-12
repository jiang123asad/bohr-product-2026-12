# Output contract — experiment feasibility review

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`. Recognized contract keys
are aliased at the top level.

## `review.json`

```json
{
  "plans": [
    {"plan": "V2", "label": "confirmatory", "score": 100.0,
     "decision": "feasible",
     "categories": {"hypothesis_variables": {"status": "pass", "details": [], "weight": 15}},
     "blockers": [], "resources": [], "cost_rows": [],
     "known_cost": 4.5, "unknown_cost_items": [], "declared_budget": 7000,
     "within_budget": true, "duration_days": 7, "start_day": 14,
     "finish_day": 21, "within_deadline": true, "n": 60,
     "ethics_status": "approved"}
  ],
  "contract": [...],
  "deadline_days": 60,
  "budget": 7000,
  "recommended": "V2",
  "scope": "desk review against a prospective contract; not an approval"
}
```

## `feasibility_matrix.csv`

`plan, category, label, weight, status, details` — 7 rows per plan.

## `resource_status.csv`

`plan, kind, requirement, required_spec, required_qty, resource, status,
contract_spec, lead_time_days, unit_price, source, note`.

Status: `available`, `partial`, `outsourced`, `procure`, `missing`, `unknown`.

## `budget.csv`

`plan, item, qty, unit_price, line_total, status`. Status is `known`,
`unknown_price`, or `in_kind_no_charge`.

## `blockers.csv`

`plan, category, severity` (`critical|major|minor`), `issue`, `resolution`,
`owner`, `status`.

## `scorecard.csv`

`plan, label, score, decision, known_cost, duration_days, finish_day,
within_deadline, within_budget, critical_blockers, recommended`.

## `review.md`

Decision summary, seven-category matrix, blocking items, time/budget arithmetic,
resource status, method, limits + the prospective-contract disclaimer.

## Status semantics

- `ok`: 3 plans, a non-empty contract, no plan in `insufficient_information`.
- `partial`: fewer than 3 plans, no contract, or an information-insufficient plan.
- `empty`: no plans.
- `error`: unreadable case.

## Decision semantics

`feasible` requires score ≥80 with no conditional category and no critical
blocker. `conditionally_feasible` requires score ≥50 with no critical blocker.
`not_feasible` means a critical blocker. `insufficient_information` means ≥4
unknown categories; it is never promoted to feasible.

## Contract disclaimer

The output must state that prices/statuses are prospective planning inputs, not
verified vendor quotes, bookings, safety approvals or ethics approvals, and that
the review does not authorise execution.
