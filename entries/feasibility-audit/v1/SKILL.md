---
name: experiment-feasibility-review
description: Review versioned experiment plans against a prospective resource, price and booking contract. It checks seven categories (hypothesis/variables, controls, equipment/materials, time/cost, parameter range, risk/anomaly, ethics/safety), converts quantities and units, checks throughput and sample totals, grades risks by completeness, separates confirmed gaps from open questions, computes start/finish and known-cost arithmetic, scores each plan, lists executable blockers, and recommends one version. Missing plan content is scored as unknown, never as satisfied. Use when a task asks whether a protocol is feasible, what is missing, whether the budget/deadline works, which version to run, or for a pre-review checklist.
---

# Experiment feasibility review

This Skill is a desk review, not an approval. It compares each candidate plan
with the supplied prospective contract, treats anything not stated as `unknown`,
and produces a scored, evidence-located checklist with executable blockers. A
contract price is a planning input, not a vendor quote; a contract status is not a
booking.

## When to use

Use when the input contains:

- 2–3 versioned plans (structured or text), and
- a resource/price/booking contract, inventory, or constraints (equipment,
  materials, samples, approvals, lead times, capacity, quantities, units);
- a request for feasibility, gap analysis, pre-review, budget/time check, or a
  recommendation among versions.

Typical triggers: `feasibility`, `can we run this`, `gap analysis`, `resource
check`, `budget`, `timeline`, `blockers`, `pre-review`, `可行性`, `资源核查`,
`预算`, `排期`, `缺口`.

Do not use for: executing the plan, obtaining quotes/bookings/approvals, or
scientific peer review of the hypothesis.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `candidate_plans` / `plans` / `versions`, `resource_contract` / `resources`, `deadline_days`, `budget`, `output_contract` |
| `/input/task.md` | no | review emphasis |
| plan files | optional | `plan*.md`, `candidate*.md`, `v1/v2/v3` |
| resource CSV/JSON | optional | `resources.csv`, `contract.json` |

If the contract is absent, every resource is `unknown`; the review cannot call a
plan feasible.

## Outputs

| File | Purpose |
|---|---|
| `review.md` | decision summary, seven-category evidence + locators, risk register, blockers, time/cost drivers and formulas, resource quantity table, gaps vs uncertainties, method, limits |
| `review.json` | full plan results + contract + recommendation + scope |
| `feasibility_matrix.csv` | plan × category status/details/weight/locator |
| `resource_status.csv` | requirement → match rule, contract row, converted quantities, shortfall, throughput days, status, source/locator, note |
| `budget.csv` | line items with qty/unit, price basis, known/unknown price, totals |
| `blockers.csv` | severity, category, issue, resolution, owner, status, locator, basis |
| `scorecard.csv` | score/100, decision, cost, n/sample total, start/duration/finish, deadlines/budget, risk completeness, critical blockers, recommended |
| `risk_register.csv` | failure modes, severity + source, detection/mitigation/stop rule/fallback, owner, evidence, locator, completeness, missing fields |
| `gaps.csv` | confirmed missing/partial/mismatch items (objective facts) with blocking flag, next action, owner |
| `uncertainty.csv` | open questions / assumptions (not confirmed gaps) with impact and how to resolve |
| `contract_checklist.json` | per-field check of `output_contract` against actual result values (type, presence, empty, mapped alias, ok) |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty, missing, artifacts, validation |

## Workflow

### 1. Run the review

```bash
python -X utf8 -B /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

The runner loads all plans and the contract, parses structured fields and free
text, evaluates the seven categories, computes time/cost, scores and recommends.
It also checks each `output_contract` field against the actual result value.

### 2. Read the decision summary

`scorecard.csv` gives one row per plan:

- score /100 (weights: hypothesis 15, controls 15, resources 15, time/cost 15,
  parameters 10, risk 15, ethics 15);
- decision `feasible`, `conditionally_feasible`, `not_feasible`,
  `insufficient_information`;
- known cost, n / required samples, start/duration/finish, deadline and budget
  flags, complete risk count, critical blocker count;
- `recommended` (exactly one; provisional if every plan is
  `insufficient_information`).

### 3. Work the blockers and gaps

`blockers.csv` is the actionable output. Each row has severity, category, issue,
resolution, owner, status, source locator and rule basis. Resolve critical items
first; do not mark a plan feasible because a blocker is inconvenient.
`gaps.csv` lists confirmed facts (e.g. item absent from contract, quantity
shortfall); `uncertainty.csv` lists things the input leaves open (missing
quantity, missing price, unverified lead time). Keep them separate: an open
question is not proof of a shortfall.

### 4. Validate

```bash
python -X utf8 -B /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` independently recomputes: `output_contract` fields and
`contract_checklist.json`; seven-category coverage and weighted score; the
decision rule (unknown count, conditional count, critical blockers); finish =
start + duration and max start driver; quantity unit conversion, shortfall and
throughput days; sample total; cost sums and budget flag; risk completeness;
parameter domain membership; ethics status; blocker fields; artifact hashes and
CSV row counts.

## Method and rubric

1. **Plan loading.** Structured `candidate_plans`, a `plans` dict/list, or
   `plan*.md`/`candidate*.md` files. Each plan gets an id/label and text
   (with `text_chars` and `text_sha256` for drift checks).
2. **Requirement extraction.**
   - structured equipment/materials/resources lists;
   - contract names found in the plan text (same line only, no quantity borrowed
     from an adjacent line);
   - headed bullet/table sections for equipment and materials;
   - `n = ...`, `groups`, `replicates`, `duration ... days`, `budget ...`,
     parameter domains (range/list/inequality), risk bullets/labels, ethics
     triggers/status/lead/SDS, objective and variables from headed text.
   Missing fields stay `None`/unknown.
3. **Resource matching.** Exact normalized name, then substring, then token
   overlap with a type bonus. A requirement with no contract row is `unknown` —
   **not** available. Sample rows are reserved for the sample-total check, even
   if the plan text mentions "samples".
4. **Quantity and units.** Parse qty + unit (including strings like `2 L`).
   Convert compatible units (mass g/kg/mg/µg, volume L/mL/µL, count singular/
   plural). Unit mismatch → `partial`, quantity not verified. `required >
   contract` → `missing` with `shortfall_qty`. Missing required quantity (for
   materials) or missing contract quantity → `partial`/`unknown`.
   Throughput: `days_needed = ceil(required / capacity_per_day)`; if
   `days_needed > plan duration` → `partial`.
   Samples: when `n` is per group, `required_samples = n × groups × replicates`;
   otherwise `n` as stated. `required_samples > contract sample qty` →
   `missing`; `sample_basis` and the formula are recorded.
5. **Status vocabulary.** `available`, `partial` (spec/quantity/throughput
   mismatch or unverified), `outsourced`, `procure` (lead time/price known),
   `missing`, `unknown`. A contract quantity below the requirement is `missing`;
   insufficient per-day capacity is `partial`.
6. **Time arithmetic.**

   ```
   start = max(
     booking_wait_days for matched resources,
     procurement/outsource lead_time_days for matched resources,
     approval_lead_days for matched approval rows,
     ethics approval_lead_days from the plan,
     pending/unknown ethics lead time (if stated)
   )
   finish = start + plan duration
   within_deadline = finish <= deadline
   ```

   `start_drivers` records every contributing wait and `start_basis` the max.
   A missing resource has no lead time (it blocks, it does not "arrive late").
7. **Budget arithmetic.** Convert required quantity to the price unit; sum
   `qty × unit_price` only for known prices (`known_cost`). `day_rate` prices use
   usage days. Unknown-price items are listed separately; if a declared budget
   exists and any price is unknown, `within_budget` is `None` (unknown), never
   guessed. Sample rows with no price and status available/outsourced are
   in-kind/no-charge; missing/unknown sample rows remain unknown-price.
8. **Seven categories.** Each is `pass`, `conditional`, `unknown` or `fail`:
   - hypothesis/variables: objective + operational name/unit/measurement;
   - controls: negative + positive + randomisation/blocking, negation-aware
     ("no positive control", "positive control is not included");
   - equipment/materials: all requirements pass/available/outsourced/procure,
     no partial/unknown, no shortfall, no unit mismatch;
   - time/cost: duration + budget known, within deadline and budget;
   - parameter range: unit + domain (finite values, min/max, inequality, unit
     conversion); outside domain → `fail`; missing unit/domain/value →
     `conditional`/`unknown`;
   - risk/anomaly: `pass` only with ≥3 handled failure modes (mitigation
     plus detection, stop rule or fallback); complete = all three of
     detection+mitigation+stop rule; incomplete modes → `conditional`;
     any critical unmitigated mode → `fail`. Severity is `stated` when given,
     otherwise `derived:keyword` or `not_stated`;
   - ethics/safety: current approval + SDS/hazard handling when relevant;
     "no human/animal/hazardous trigger" is recorded as no-trigger;
     "no ethics approval required" becomes `not_required`.
9. **Score.** Weight × {pass 1.0, conditional 0.5, unknown 0.25, fail 0}.
10. **Decision.**
    - ≥4 unknown categories → `insufficient_information`;
    - any critical blocker → `not_feasible`;
    - ≥80 and no `conditional`, `unknown` or `fail` category → `feasible`;
    - ≥50 → `conditionally_feasible`;
    - otherwise `not_feasible`.
11. **Recommendation.** Highest score; tie-break lower known cost. Exactly one
    `recommended=true`. If all plans are `insufficient_information`, the
    recommendation is marked provisional with a rationale.
12. **Gaps vs uncertainties.** Confirmed blockers/mismatches/shortfalls go to
    `gaps.csv` (blocking `yes`); missing quantities/prices/lead times, pending
    approvals without a date, and unverified compatibility go to
    `uncertainty.csv`. `result.missing` mirrors confirmed gaps;
    `result.uncertainty` mirrors open questions.
13. **Output-contract self-check.** Each field in `output_contract` is mapped via
    aliases (`review`/`scorecard`/`blockers`/`risk_register`/`gaps`/budget/etc.),
    typed (`object`/`array`/`string`/`number`/`boolean`), checked for presence
    and emptiness, and reported in `contract_checklist.json` and
    `result.contract_selfcheck`.
14. **Contract disclaimer.** Prices/statuses are prospective planning inputs,
    not vendor quotes/bookings/approvals. The review does not authorise execution.

### Quality bar

- Every category decision has a plan/contract locator.
- Every required item has a resource status, including `unknown`.
- Quantity/unit conversion, shortfall, throughput days and sample total are
  shown, not asserted.
- Finish, start drivers and cost arithmetic are shown, not asserted.
- Every blocker has a resolution, owner and locator.
- Every risk has completeness and missing fields; per-risk blockers are listed.
- Three versions are compared on the same rubric.

## Failure handling

| Situation | Action |
|---|---|
| No plans | `status: empty` |
| <3 plans | `partial`; review what exists |
| No contract | all resources `unknown`; no plan can be `feasible`; `partial` |
| Plan text omits a requirement | `unknown`, not satisfied |
| Contract row lacks status | `unknown` |
| Unit mismatch | `partial`; quantity not verified; gap + next action |
| Quantity shortfall | `missing`; `shortfall_qty`; critical blocker |
| Throughput needs more days than plan | `partial`; note days needed; gap |
| Price missing | cost `unknown`; budget `unknown`; uncertainty row |
| Lead time > deadline | `within_deadline=false`; major/critical blocker |
| Sample total < required | `missing`; critical blocker |
| Risk mode incomplete | `conditional`; per-risk blocker; gap |
| Ethics approval absent | critical blocker; `not_feasible`/conditional |
| Parameter outside domain | `fail`; critical blocker |
| Contract field wrong/missing | checklist `ok=false`; validate fails |
| Score boundary | decision rule is explicit; no rounding to "feasible" |

## Limits

- A desk review cannot verify that a contract row is a real quote or booking.
- Free-text plan parsing is conservative; omitted requirements become unknown,
  which may under-score a plan.
- Unit conversion covers common mass/volume/count units only; unknown units are
  reported as mismatches rather than guessed.
- Risk severity derived from keywords is a heuristic; stated severity wins.
- Scores are a decision aid, not a regulatory or ethics approval.
- The Skill does not execute the plan or purchase anything.

## Minimal synthetic examples

`examples/mini_case.json` has 3 plans and a contract:

- V2 (confirmatory) → `feasible`, recommended;
- V1 (minimum, pending ethics, no positive control, incomplete risk) →
  `conditionally_feasible`;
- V3 (LC-MS missing, n=120 > 80 samples, temperature 90 °C outside 20–80) →
  `not_feasible` with critical blockers;
- unknown/missing resources are not treated as available;
- validator `ok`.

`examples/mini_case_quantity.json` isolates unit conversion, throughput,
sample total, risk completeness, negation-aware controls/ethics, finite
parameter domains and `output_contract` aliases (9/9 fields ok).

A case with no contract/one plan returns `partial`, and no plan is `feasible`.
Run `python -X utf8 -B scripts/selftest.py` and
`python -X utf8 -B scripts/test_rules.py`; see `examples/expected.md`.
