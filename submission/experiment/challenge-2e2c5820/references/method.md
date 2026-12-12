# Method — experiment feasibility review

## 1. Plan parsing

The loader accepts:

- `case.candidate_plans` / `plans` / `versions` as a list or a dict keyed by
  version;
- `plan*.md`, `candidate*.md`, `v1/v2/v3*.md` files;
- each plan's structured fields (`objective`, `variables`, `controls`,
  `equipment`, `materials`, `n_per_group`, `duration_days`, `budget`,
  `parameters`, `risks`, `ethics`).

Free text is scanned for contract names, `n = ...`, `duration ... days`,
`budget ...` and `parameter = value unit`. Missing fields stay `None`.

## 2. Contract parsing

`case.resource_contract` / `resources` / `inventory` / `facilities`, or a
`resources.csv` / `contract.json` file. Each row:

```
name, type (equipment|material|service|sample|approval),
status (available|partial|outsourced|procure|missing|unknown),
spec, qty, unit, capacity_per_day, lead_time_days, unit_price, currency,
booking_wait_days, approval_lead_days, outsource_allowed, valid_until, notes
```

A contract row without a status is `unknown`.

## 3. Requirement matching

For each plan equipment/material requirement:

1. exact normalized name;
2. substring either direction;
3. token overlap ≥1.

No match → status `unknown`, note “Not in the prospective contract; availability
is NOT assumed.”

Spec mismatch → `partial`. Contract qty < required qty → `missing`. Capacity/day
< required/day → `partial`. The plan's `n` is also checked against a contract
`sample` row; n > available → `missing`.

## 4. Time

```
start = max(approval_lead_days, procurement lead times for procure/outsourced,
            booking_wait_days, ethics_lead_days)
finish = start + plan duration_days
within_deadline = finish <= deadline_days
```

A `missing` or `unknown` resource does not contribute a lead time; it is a
blocker, not a delay. If duration or deadline is missing, the corresponding
comparison is `unknown`.

## 5. Cost

```
known_cost = Σ (required_qty × unit_price)   for known prices
unknown_cost_items = items with no price
within_budget = known_cost <= declared_budget   only if no unknown prices
```

A sample row with no price and status available/outsourced is treated as
in-kind/no-charge, not as an unknown price. A missing/unknown resource with no
price remains an unknown-price item.

## 6. Seven categories

| Key | Weight | Pass condition |
|---|---:|---|
| hypothesis_variables | 15 | objective + at least one variable with name/unit/measurement or definition |
| controls | 15 | negative/vehicle + positive/reference + randomisation/blocking |
| equipment_materials | 15 | every requirement available/outsourced/procure; no partial/unknown |
| time_cost | 15 | duration + budget known; within deadline and budget |
| parameter_range | 10 | every parameter has unit and bounded range; values inside |
| risk_anomaly | 15 | ≥3 failure modes with detection/mitigation/stop |
| ethics_safety | 15 | current approval + SDS/hazard handling when relevant |

Status: `pass`, `conditional`, `unknown`, `fail`.

## 7. Score and decision

```
score = Σ weight × {pass:1.0, conditional:0.5, unknown:0.25, fail:0}
```

```
unknown_count >= 4                     -> insufficient_information
any critical blocker                   -> not_feasible
score >= 80 and conditional_count == 0 -> feasible
score >= 50                            -> conditionally_feasible
otherwise                              -> not_feasible
```

Critical blockers: missing equipment/material with no alternative, sample
shortfall, parameter outside range, missing ethics approval, known cost over
budget. Major: deadline overrun. Minor: missing positive control, partial time/
cost, missing risk detail, pending approval with a lead time.

## 8. Recommendation

Highest score; tie-break lower known cost. Exactly one `recommended=true`. If all
plans are `insufficient_information`, the highest-scoring one is still named, but
the report says the recommendation is provisional.

## 9. Contract disclaimer

Every report starts with: the contract is a planning input, not a vendor quote, a
confirmed booking or a safety/ethics approval; the review is not an approval and
does not authorise execution.

## 10. Determinism

Plan order, resource matching and scores are deterministic. No random seed. The
same plans + contract produce the same scorecard.
