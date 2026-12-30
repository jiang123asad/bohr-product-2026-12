# Method — experiment feasibility review

## 1. Plan parsing

The loader accepts:

- `case.candidate_plans` / `plans` / `versions` as a list or a dict keyed by
  version, plus `plan*.md`, `candidate*.md`, `v1/v2/v3*.md` files;
- each plan's structured fields (`objective`, `variables`, `controls`,
  `equipment`, `materials`, `resources`, `n_per_group`, `groups`, `replicates`,
  `duration_days`, `budget`, `parameters`, `risks`, `ethics`);
- plan text (`text` / `markdown` / `content` / `description` / `summary` /
  `sections` / `steps` / nested `plan`), scanned for objectives, variables,
  contract names, headed bullet/table requirement lists, risk bullets/labels,
  parameter values, `n`, duration, budget, and ethics triggers/status.

Each plan stores `text_chars` and `text_sha256` so a changed plan text is visible.
Missing fields stay `None`/unknown.

## 2. Contract parsing

`case.resource_contract` / `resources` / `inventory` / `facilities` /
`booking_contract` / `price_contract`, or a `resources.csv` / `contract.json`
file. Each row:

```
name, type (equipment|material|service|sample|approval),
status (available|partial|outsourced|procure|missing|unknown),
spec, qty, unit, capacity_per_day, lead_time_days, booking_wait_days,
approval_lead_days, unit_price, day_rate, currency, price_basis,
outsource_allowed, valid_until, notes, source
```

A row without a status is `unknown`. Contract-level metadata
(`booking_wait_days`, `approval_lead_days`, `currency`, `valid_until`, `as_of`,
`contract_version`) is preserved in `review.contract_meta`. Each row keeps a
`source`/`row` locator.

## 3. Requirement matching and quantity

For each plan equipment/material requirement:

1. exact normalized name;
2. substring either direction;
3. token overlap ≥1, with a type bonus (equipment ↔ equipment, etc.).

No match → status `unknown`, note “Not in the prospective contract; availability
is NOT assumed.” Contract names mentioned in plan text use the same line only
(so a quantity on a neighbouring line is not borrowed), and sample rows are
excluded from text matching because samples are checked by the sample-total
rule. Headed bullet/table sections are parsed only when structured lists are
missing the item.

Status rules:

- spec differs → `partial`; spec not stated in plan → note only (availability
  checked); contract spec missing while plan states one → note;
- quantity present in both: convert compatible units (mass g/kg/mg/µg, volume
  L/mL/µL, count singular/plural); `required_after_conversion > contract_qty` →
  `missing` with `shortfall_qty`; equal/lower → note;
- unit mismatch → `partial`, quantity not verified;
- contract quantity missing for a material → `partial`;
- plan quantity missing for a material → `partial`;
- `days_needed = ceil(required / capacity_per_day)`; if `days_needed > plan
  duration` → `partial`; if duration unknown → note, no day comparison;
- `qty_per_day` requirement: compare against `capacity_per_day`; over capacity
  → `partial`;
- `procure`/`outsourced`: stock-count check not applicable; lead time and price
  still contribute to start/cost.

Samples: if `n` is per group, `required_samples = n × groups × replicates`;
otherwise `n` as stated (`groups`/`replicates` default 1 when absent).
`required_samples > contract sample qty` → `missing` with shortfall;
`required_samples <= qty` → available/contract status; sample rows with
`capacity_per_day` also check throughput days. `sample_basis` records the
formula and source.

## 4. Time

```
start = max(
  booking_wait_days of matched contract rows,
  lead_time_days of matched procure/outsourced rows,
  approval_lead_days of matched approval rows,
  contract-level booking/approval waits,
  ethics approval_lead_days (structured or text),
  pending/unknown ethics lead time when stated
)
finish = start + plan duration_days
within_deadline = finish <= deadline_days
```

Only matched resources contribute resource waits; unrelated contract rows do
not. `start_drivers` lists every contributing wait; `start_basis` gives the max.
A `missing` or `unknown` resource does not contribute a lead time; it is a
blocker, not a delay. If duration or deadline is missing, the corresponding
comparison is `unknown` (`None`).

## 5. Cost

```
known_cost = Σ (required_qty_in_price_unit × unit_price)
             for rows with known price; per-day prices use usage days
unknown_cost_items = items with no price
within_budget = known_cost <= declared_budget   only if a budget is declared
                and there are no unknown-price items; else None
```

Quantity conversion uses the contract unit when compatible; incompatible units
make the line `unknown_price`. A sample row with no price and status
available/outsourced/procure is treated as in-kind/no-charge; a missing/unknown
sample row with no price remains an unknown-price item. `price_basis` is
`per_day` for `day_rate` rows and `per_unit` otherwise.

## 6. Seven categories

| Key | Weight | Pass condition |
|---|---:|---|
| hypothesis_variables | 15 | objective + at least one variable with name/unit/measurement or definition |
| controls | 15 | negative/vehicle + positive/reference + randomisation/blocking, negation-aware |
| equipment_materials | 15 | all requirements available/outsourced/procure; no partial/unknown/missing; no shortfall; no unit mismatch |
| time_cost | 15 | duration + budget known; within deadline and budget; no unknown-price items |
| parameter_range | 10 | every parameter has unit + domain (finite values, min/max, inequality); values inside; unit conversion where needed |
| risk_anomaly | 15 | ≥3 handled failure modes (mitigation + detection/stop rule/fallback); no critical unmitigated mode; complete = all three of detection+mitigation+stop rule |
| ethics_safety | 15 | current approval (or not required/no trigger) + SDS/hazard handling when relevant |

Status semantics:

- `pass`: all criteria met;
- `conditional`: some information present but incomplete/unverified (e.g.
  missing positive control, unknown-price item, incomplete risk mode, missing
  unit/domain, pending approval with lead time, spec differs);
- `unknown`: nothing usable (no parameters, no risks, no ethics statement, no
  objective/variables, no requirements);
- `fail`: a stated value is outside the stated domain, a required item is
  missing with a shortfall/absent contract row, a critical unmitigated risk, or
  known cost over budget / deadline overrun where stated (parameter outside →
  fail; missing resource/shortfall → critical blocker and fail).

Negation handling: `has_affirmed` ignores a control term preceded by `no/not/
without/non/...` or followed by `is not included/omitted/absent/...`. Ethics
strips clauses beginning with no/not/without/never/free of/exempt from before
looking for human/animal/hazard triggers. "No ethics approval required" maps to
`not_required`.

Parameter domains: `parse_domain` accepts dict `{"min","max"}` or
`{"values":[...]}`, lists, ranges `20-80`, inequalities `>=3`, and comma lists.
`domain_unit` converts the value/domain when units differ. Parameter state is
`inside`, `outside` or `incomplete`; `pass` requires all `inside`; `fail`
requires at least one `outside`; `conditional` means no outside and some
incomplete; `unknown` means no parameter or all incomplete.

## 7. Risk grading

Each risk is normalized to:

```
risk, description, severity, severity_source, likelihood,
detection, mitigation, stop_rule, fallback, owner, evidence, locator,
completeness (complete|partial|incomplete), missing_fields[]
```

Completeness needs all three of `detection`, `mitigation`, `stop_rule`.
Structured fields win; missing fields can be filled from the plan text sentence
mentioning the risk (detection/monitoring/check, mitigation/repeat/switch,
stop/halt if...) or from the risk entry itself when it carries a descriptive
handling clause. Severity is `stated` when supplied (`critical`/`severe` →
critical, `high`/`major`/`medium`/`moderate` → major, `low`/`minor` → minor);
otherwise `derived:keyword` or `not_stated`:

| Keyword class | Derived severity |
|---|---|
| toxic, hazard, biohazard, radioactive, corrosive, flammable, spill, exposure, injury | critical |
| contamination, failure, drift, loss, missing, delay, calibration | major |
| typo, cosmetic, minor, label | minor |
| anything else | not_stated |

`risk_anomaly` = `pass` only when ≥3 handled modes exist (each has mitigation
plus detection, stop rule or fallback) and no critical unmitigated mode;
`conditional` when modes are present but fewer than 3 are handled; `fail` when
a critical mode lacks mitigation; `unknown` when no modes. Per-risk blockers
list missing detection/mitigation/stop rule and critical severity; a handled
mode may still be `complete` only when all three fields are present.

## 8. Score and decision

```
score = Σ weight × {pass:1.0, conditional:0.5, unknown:0.25, fail:0}
```

```
unknown_count >= 4                                     -> insufficient_information
any critical blocker                                   -> not_feasible
score >= 80 and conditional_count == 0
and unknown_count == 0 and fail_count == 0             -> feasible
score >= 50                                            -> conditionally_feasible
otherwise                                              -> not_feasible
```

Critical blockers: per-item resource missing/quantity shortfall, sample
shortfall, category `fail` for equipment/materials, ethics/safety, parameter
range or risk/anomaly, and known cost over budget. Major: deadline overrun,
incomplete risk mode with major/critical severity, and `conditional` equipment/
materials, ethics/safety or parameter range (spec/unit mismatch, pending
approval with a lead time). Minor: `conditional` controls/risk/time, any
`unknown` category, missing positive control, unknown-price item, missing budget,
missing approval lead time, missing risk detail without severity.

## 9. Gaps vs uncertainties

- `gaps.csv` (`result.gaps`, mirrored to `result.missing`): confirmed objective
  facts — item not in contract, contract missing, quantity shortfall, unit
  mismatch, spec mismatch, sample shortfall, parameter outside domain, missing
  approval, over budget, deadline overrun, critical risk missing mitigation,
  risk mode incomplete. Each row has `gap_type`, `blocking` (`yes/no`),
  `next_action`, `owner`, `locator`, `severity`.
- `uncertainty.csv` (`result.uncertainties`, mirrored to
  `result.uncertainty`): open questions — resource amount not stated, price not
  stated, duration/budget not stated, lead time unknown, approval status
  unknown/pending without a date, compatibility not verified. Each row has
  `kind`, `impact`, `how_to_resolve`.

An unknown resource is never promoted to available; an open question is not
turned into a confirmed shortfall.

## 10. Recommendation

Highest score; tie-break lower known cost. Exactly one `recommended=true`. If all
plans are `insufficient_information`, the highest-scoring one is still named, but
`recommendation.provisional=true` and the rationale says so.

## 11. Output-contract self-check

`check_output_contract(contract, result)` maps each requested field through
aliases (e.g. `feasibility_review` → `review`, `plan_scores` → `scorecard`,
`blocking_items` → `blockers`, `risk_assessment` → `risk_register`,
`missing_information` → `gaps`, `cost_breakdown` → `budget`,
`resource_statuses` → `resource_status`, `verdict` → `recommendation`,
`summary_counts` → `counts`), normalizes expected types (`object`/`dict`,
`array`/`list`, `string`, `number`/`integer`, `boolean`), and records
`present`, `actual_type`, `empty`, `ok`, `note`. `contract_checklist.json` and
`result.contract_selfcheck` carry the same entries and summary (`total`, `ok`,
`failed`, `empty`, `unmapped`, `failed_fields`, `contract_type`). Empty lists
remain lists (not null) when mapped.

## 12. Contract disclaimer

Every report starts with: the contract is a planning input, not a vendor quote, a
confirmed booking or a safety/ethics approval; the review is not an approval and
does not authorise execution.

## 13. Determinism

Plan order, resource matching, unit conversion, scoring and recommendation are
deterministic. No random seed, no network. The same plans + contract produce the
same scorecard and hashes (apart from timestamps in `result.json`/validation).
