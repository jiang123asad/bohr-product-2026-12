---
name: experiment-feasibility-review
description: Review three versioned experiment plans against a prospective resource, price and booking contract. It checks seven categories (hypothesis/variables, controls, equipment/materials, time/cost, parameter range, risk/anomaly, ethics/safety), maps every requirement to available/partial/outsourced/procure/missing/unknown, computes start/finish and known-cost arithmetic, scores each plan, lists executable blockers, and recommends one version. Missing plan content is scored as unknown, never as satisfied. Use when a task asks whether a protocol is feasible, what is missing, whether the budget/deadline works, which version to run, or for a pre-review checklist.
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
  materials, samples, approvals, lead times, capacity);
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
| `/input/case.json` | yes | `candidate_plans` / `plans` / `versions`, `resource_contract` / `resources`, `deadline_days`, `budget`, contract |
| `/input/task.md` | no | review emphasis |
| plan files | optional | `plan*.md`, `candidate*.md`, `v1/v2/v3` |
| resource CSV/JSON | optional | `resources.csv`, `contract.json` |

If the contract is absent, every resource is `unknown`; the review cannot call a
plan feasible.

## Outputs

| File | Purpose |
|---|---|
| `review.md` | decision summary, seven-category matrix, blockers, time/cost arithmetic, resource table, method, limits |
| `review.json` | full plan results + contract + recommendation + scope |
| `feasibility_matrix.csv` | plan × category status/details/weight |
| `resource_status.csv` | requirement → contract row/status/lead time/price/note |
| `budget.csv` | line items, known/unknown price, totals |
| `blockers.csv` | severity, category, issue, resolution, owner, status |
| `scorecard.csv` | score/100, decision, cost, duration, critical blockers, recommended |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty |

## Workflow

### 1. Run the review

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

The baseline loads all plans and the contract, parses structured fields and
free text, evaluates the seven categories, computes time/cost, scores and
recommends.

### 2. Read the decision summary

`scorecard.csv` gives one row per plan:

- score /100 (weights: hypothesis 15, controls 15, resources 15, time/cost 15,
  parameters 10, risk 15, ethics 15);
- decision `feasible`, `conditionally_feasible`, `not_feasible`,
  `insufficient_information`;
- known cost, duration/finish, critical blocker count;
- `recommended` (exactly one).

### 3. Work the blockers

`blockers.csv` is the actionable output. Each row has severity, category, issue,
resolution, owner and status. Resolve critical items first; do not mark a plan
feasible because a blocker is inconvenient.

### 4. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` checks the seven-category coverage, score range, one recommended
plan, finish = start + duration, known-cost sums, unknown-resource handling and
the prospective-contract disclaimer.

## Method and rubric

1. **Plan loading.** Structured `candidate_plans`, a `plans` dict/list, or
   `plan*.md`/`candidate*.md` files. Each plan gets an id/label and a text.
2. **Requirement extraction.**
   - structured equipment/materials lists;
   - contract names found in the plan text;
   - `n = ...`, `duration ... days`, `budget ...`, `parameter = value unit`.
   Missing fields stay `None`/unknown.
3. **Resource matching.** Exact normalized name, then substring, then token
   overlap. A requirement with no contract row is `unknown` — **not** available.
4. **Status vocabulary.** `available`, `partial` (spec/capacity mismatch),
   `outsourced`, `procure` (price/lead time known), `missing`, `unknown`.
   A contract quantity below the required n is `missing`; capacity below the
   required per-day load is `partial`.
5. **Time arithmetic.**

   ```
   start = max(approval lead, procurement lead, booking wait, ethics lead)
   finish = start + plan duration
   within_deadline = finish <= deadline
   ```

   A missing resource has no lead time (it blocks, it does not "arrive late").
6. **Budget arithmetic.** Sum `qty × unit_price` only for known prices; list
   unknown-price items separately; `within_budget` is `unknown` if any required
   price is missing.
7. **Seven categories.** Each is `pass`, `conditional`, `unknown` or `fail`:
   - hypothesis/variables: objective + operational name/unit/measurement;
   - controls: negative + positive + randomisation/blocking;
   - equipment/materials: all requirements pass/conditional;
   - time/cost: duration + budget known and within limits;
   - parameter range: unit + bounded range, values inside;
   - risk/anomaly: ≥3 failure modes with detection/mitigation/stop;
   - ethics/safety: current approval + SDS/hazard handling.
8. **Score.** Weight × {pass 1.0, conditional 0.5, unknown 0.25, fail 0}.
9. **Decision.**
   - ≥4 unknown categories → `insufficient_information`;
   - any critical blocker → `not_feasible`;
   - ≥80 and no conditional category → `feasible`;
   - ≥50 → `conditionally_feasible`;
   - otherwise `not_feasible`.
10. **Recommendation.** Highest score; tie-break lower known cost. Exactly one
    `recommended=true`.
11. **Contract disclaimer.** Prices/statuses are prospective planning inputs,
    not vendor quotes/bookings/approvals. The review does not authorise execution.

### Quality bar

- Every category decision has a plan/contract locator.
- Every required item has a resource status, including `unknown`.
- Finish and cost arithmetic is shown, not asserted.
- Every blocker has a resolution and owner.
- Three versions are compared on the same rubric.

## Failure handling

| Situation | Action |
|---|---|
| No plans | `status: empty` |
| <3 plans | `partial`; review what exists |
| No contract | all resources `unknown`; no plan can be `feasible`; `partial` |
| Plan text omits a requirement | `unknown`, not satisfied |
| Contract row lacks status | `unknown` |
| Price missing | cost `unknown`; budget `unknown` |
| Lead time > deadline | `within_deadline=false`; major/critical blocker |
| Sample availability < n | `missing`; critical blocker |
| Ethics approval absent | critical blocker; `not_feasible`/conditional |
| Score boundary | decision rule is explicit; no rounding to "feasible" |

## Limits

- A desk review cannot verify that a contract row is a real quote or booking.
- Free-text plan parsing is conservative; omitted requirements become unknown,
  which may under-score a plan.
- Scores are a decision aid, not a regulatory or ethics approval.
- The Skill does not execute the plan or purchase anything.

## Minimal synthetic example

`examples/mini_case.json` has 3 plans and a contract:

- V2 (confirmatory) → `feasible`, recommended;
- V1 (minimum, pending ethics, no positive control) → `conditionally_feasible`;
- V3 (LC-MS missing, n=120 > 80 samples, temperature 90 °C outside 20–80) →
  `not_feasible` with critical blockers;
- unknown/missing resources are not treated as available;
- validator `ok`.

A case with no contract/one plan returns `partial`, and no plan is `feasible`.
See `examples/expected.md`.
