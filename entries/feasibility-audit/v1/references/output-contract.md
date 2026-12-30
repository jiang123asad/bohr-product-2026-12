# Output contract — experiment feasibility review

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`, plus `review`,
`scorecard`, `counts`, `blockers`, `resource_status`, `feasibility_matrix`,
`budget`, `risk_register`, `gaps`, `uncertainties`, `recommendation`, `timeline`,
`contract_checklist` and `contract_selfcheck`. Recognized contract keys are
aliased at the top level.

## `review.json`

```json
{
  "plans": [
    {
      "plan": "V2", "label": "confirmatory", "score": 100.0,
      "decision": "feasible", "recommended": true,
      "categories": {
        "hypothesis_variables": {"status": "pass", "details": ["..."],
                                 "weight": 15, "locator": "plan.objective/variables"}
      },
      "blockers": [], "resources": [], "cost_rows": [],
      "known_cost": 4.5, "unknown_cost_items": [], "declared_budget": 6000,
      "within_budget": true, "duration_days": 7, "duration_source": "plan.duration_days",
      "n": 60, "n_unit": "per_group", "groups": 1, "replicates": 1,
      "required_samples": 60, "sample_basis": "n=60/group x 1 group(s) x 1 replicate(s) = 60",
      "start_day": 14, "start_basis": "max: Compound X lead_time 14 d",
      "start_drivers": [{"driver": "Compound X lead_time", "days": 14, "source": "..."}],
      "finish_day": 21, "within_deadline": true,
      "ethics_status": "approved", "ethics": {"approval_status": "approved", "...": "..."},
      "params": [], "risks": [], "risk_complete": 4, "risk_count": 4,
      "controls": [], "variables": [], "objective": "...",
      "text_sha256": "...", "source": "plan"
    }
  ],
  "contract": [],
  "contract_meta": {"contract_version": "...", "as_of": "...", "valid_until": "..."},
  "deadline_days": 60,
  "budget": 6000,
  "recommended": "V2",
  "recommendation": {"plan": "V2", "decision": "feasible", "score": 100.0,
                     "provisional": false, "rationale": "..."},
  "scope": "desk review against a prospective contract; not an approval"
}
```

`plan.params` entries: `name`, `value`/`values`, `unit`, `domain` (`values` or
`min`/`max`), `range` raw, `domain_unit`, `locator`, `source`.
`plan.risks` entries are the risk-register records filtered to the plan.

## `feasibility_matrix.csv`

`plan, category, label, weight, status, details, locator` — 7 rows per plan.
`details` is a semicolon-joined evidence list; `locator` points to the plan or
contract field used.

## `resource_status.csv`

`plan, kind, requirement, required_spec, required_qty, required_unit,
required_qty_raw, required_days, required_per_day, resource, contract_row,
contract_type, status, contract_spec, contract_qty, contract_unit,
shortfall_qty, unit_compatible, days_needed, capacity_per_day, lead_time_days,
booking_wait_days, unit_price, price_basis, match_rule, spec_match, matched_from,
source, locator, note`

Status: `available`, `partial`, `outsourced`, `procure`, `missing`, `unknown`.
`kind` is `equipment`, `materials`, or `sample`; unmatched resources have
`resource` empty, `status=unknown`, `match_rule=unmatched`. `shortfall_qty` is in
the contract unit after conversion. `unit_compatible=false` means the quantity
was not verified. `days_needed` is throughput days when capacity is stated.
`match_rule` is `exact`, `substring`, `token_overlap`, or `sample_total`.

## `budget.csv`

`plan, item, qty, qty_unit, unit_price, line_total, status, price_basis, note`.
Status is `known`, `unknown_price`, or `in_kind_no_charge`. `qty` is the
required quantity converted to the price unit when possible; `price_basis` is
`per_day` or `per_unit`.

## `blockers.csv`

`plan, category, severity` (`critical|major|minor`), `issue`, `resolution`,
`owner`, `status`, `locator`, `basis`. `basis` names the rule (for example
`resource_quantity`, `resource_missing`, `risk_incomplete`, `parameter_outside`,
`budget_overrun`, `ethics_pending`, `sample_shortfall`).

## `scorecard.csv`

`plan, label, score, decision, known_cost, n, required_samples, start_day,
duration_days, finish_day, within_deadline, within_budget, risk_complete,
critical_blockers, recommended`.

## `risk_register.csv`

`plan, risk_id, risk, severity, severity_source, likelihood, detection,
mitigation, stop_rule, fallback, owner, evidence, locator, completeness,
missing_fields`. `severity_source` is `stated`, `derived:keyword`, or
`not_stated`; `completeness` is `complete`, `partial`, or `incomplete`.

## `gaps.csv`

`plan, category, gap_type, item, detail, severity, blocking, next_action, owner,
locator`. `blocking` is `yes` or `no`; confirmed gaps only.

## `uncertainty.csv`

`plan, id, kind, detail, impact, how_to_resolve`. Open questions and assumptions
only; never counted as confirmed shortfalls.

## `contract_checklist.json`

```json
{
  "entries": [
    {"field": "plan_scores", "expected_type": "list", "mapped_to": "scorecard",
     "present": true, "actual_type": "list", "empty": false, "ok": true,
     "artifact": "", "note": ""}
  ],
  "summary": {"total": 1, "ok": 1, "failed": 0, "empty": 0, "unmapped": 0,
              "failed_fields": [], "contract_type": "object"}
}
```

A field is `ok` only when it is present in the result (or mapped alias), has the
requested type (`object`/`array`/`string`/`number`/`boolean`), and is non-empty
when non-empty is expected. Empty lists are allowed to remain lists. `failed`
counts missing/wrong-type fields; `empty` counts present but empty fields.

## `review.md`

Decision summary (decision, score, recommended/provisional), seven-category
overview and per-category evidence + locators, risk register, blocking items
with owner/locator, time/budget arithmetic with drivers and formulas, resource
quantity table, confirmed gaps vs uncertainties, method, limits, and the
prospective-contract disclaimer.

## Status semantics

- `ok`: 3 plans, a non-empty contract, no plan in `insufficient_information`.
- `partial`: fewer than 3 plans, no contract, or an information-insufficient
  plan.
- `empty`: no plans.
- `error`: unreadable case.

## Decision semantics

`feasible` requires score ≥80 with no conditional, unknown or fail category and
no critical blocker. `conditionally_feasible` requires score ≥50 with no
critical blocker. `not_feasible` means a critical blocker or score <50.
`insufficient_information` means ≥4 unknown categories; it is never promoted to
feasible.

## Contract disclaimer

The output must state that prices/statuses are prospective planning inputs, not
verified vendor quotes, bookings, safety approvals or ethics approvals, and that
the review does not authorise execution.
