---
name: bounded-experiment-optimizer
description: Build a constrained design-of-experiments plan over finite, stated factor domains. It enumerates only feasible points, evaluates safe range constraints, compares screening factorial, face-centred central composite and Latin-hypercube designs under the same constraints and run budget, recommends one, and writes the next runs with replicates and a constraint audit. It reports a response optimum only when measured response data support a fitted model; otherwise it says the optimum is unknown. Use when a task asks for an optimization design, factor ranges, DoE, response surface, screening, next runs, or constrained optimization without response data.
---

# Bounded experiment optimization

This Skill designs the next experiment; it does not invent the answer. Factors
must have finite domains; constraints are evaluated on those domains; designs are
generated from feasible points only; and a response optimum is reported only
after a model is fitted to measured data. With no response data, the output is a
design and a “cannot determine optimum” statement, not a guessed best setting.

## When to use

Use when the input contains:

- factors with finite ranges/levels (continuous or categorical);
- constraints that can be written over those factors;
- a run budget, cost/day, replicate or objective preference;
- optionally measured response data for model fitting;
- a request for DoE, screening, response surface, next runs, optimization or
  constrained design.

Typical triggers: `design of experiments`, `DoE`, `response surface`,
`optimization`, `factor ranges`, `constraints`, `next runs`, `replicates`,
`experimental design`, `正交/响应面`, `优化`, `因素`, `约束`, `下一批实验`.

Do not use for: unconstrained global optimization of an unknown function, or
claiming an optimum without data.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `factors`, `constraints`, optional `response_data`/`data`/`observations`, `run_budget`, `cost_per_run`, `duration_per_run`, `replicates`, `objective`, contract |
| `/input/task.md` | no | objective/emphasis |
| response table | optional | measured factor settings + response |

Factor fields: `name`, `range`/`levels`/`values`/`low`/`high`, `unit`, `type`.
Constraints: strings (`X + Y <= 10`, `temp <= 80`) or dicts
(`{"lhs": "X", "op": "<=", "rhs": 10}`).

## Outputs

| File | Purpose |
|---|---|
| `optimization.md` | question, domains, constraints, designs, recommendation, model status, limits |
| `design.json` | factors, constraints, feasible-point count, 3 plans, recommended, seed |
| `design.csv` | every run of every plan (with replicates) |
| `next_runs.csv` | recommended plan's runs in execution order, with centre-point notes |
| `constraints_check.csv` | every design point × constraint, `ok` + violation |
| `candidates.csv` | plan comparison: design, points, runs, replicates, info score, cost, duration, budget |
| `response_model.json` | model status, coefficients, R², LOOCV, optimum, or why not fitted |
| `plans/V*.md` | one page per design |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty |

## Workflow

### 1. Run

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

### 2. Review the domains and constraints

`design.json` and `constraints_check.csv`:

- every factor has a finite domain;
- every design point passes every constraint;
- infeasible points are dropped and counted, never quietly clamped;
- categorical factors use stated levels only.

### 3. Compare the three designs

`candidates.csv`:

- V1 screening (full/fractional factorial + centre);
- V2 face-centred central composite (RSM);
- V3 Latin hypercube (space-filling).

Compare unique points, runs with replicates, information score, known cost,
duration and run-budget status. `recommended` is one version.

### 4. Read the response model

`response_model.json`:

- `status: fitted` only if measured response rows exist and the design matrix has
  at least `p + 2` rows (the fit uses a least-squares pseudo-inverse);
  coefficients, R², LOOCV RMSE, optimum and whether it is inside the domain and
  satisfies constraints;
- otherwise `status` is `no_data`, `insufficient_rows`, `missing_dependency` or
  `fit_error`, with a reason and `optimum_status` starting `not_estimated_`.

**No fitted model → no optimum.** The report says “optimum unknown; run the
design”.

### 5. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` checks finite domains, constraint parsing/satisfaction, run/ replicate
counts, one recommendation, cost arithmetic, model-status/optimum consistency and
contract preservation.

## Method and rubric

1. **Finite domains.** Continuous range → a finite grid (default 5 levels);
   explicit levels kept; categorical levels kept. No infinite search space.
2. **Constraint parsing.** A restricted AST evaluator accepts numbers, factor
   names, `+ - * /`, unary minus, comparisons (`< <= > >= == !=`), `and/or/not`,
   parentheses. Attribute access, calls, imports, subscripts and names outside
   factor/allowed math are rejected. A constraint that cannot be parsed is
   reported, not ignored.
3. **Feasible enumeration.** Cartesian product of factor domains, filtered by all
   constraints. If the grid is large, a deterministic seeded subsample is used
   and the count is reported. `feasible_points=0` is an error, not a plan.
4. **Designs.**
   - **Screening**: full `2^k` factorial for ≤4 continuous factors, otherwise a
     half-fraction with the last column as the parity of the others; categorical
     extremes; plus centre point(s). Purpose: main effects.
   - **RSM**: face-centred central composite — `2^k` corners, `2k` axial points
     at the face, 3 centre points; categorical levels crossed. Purpose: quadratic
     response surface.
   - **LHS**: Latin hypercube over the continuous domains (one point per
     stratum per factor, seeded shuffle) with random categorical levels. Purpose:
     space-filling screening/ surrogate.
   All points are filtered by constraints; dropped points are recorded.
5. **Replicates and runs.** `n_runs = n_unique × replicates`. A run budget caps
   unique points (kept deterministically); the actual run count is reported.
6. **Cost and duration.** `known_cost = n_runs × cost_per_run` only when
   `cost_per_run` is supplied; otherwise `unknown`. Duration similarly.
7. **Information score.** A transparent heuristic: unique points / max points +
   design coverage + centre/axial bonus. It ranks plans; it is not a D-optimality
   calculation.
8. **Recommendation.** Highest information score that fits the run budget;
   tie-break fewer runs. The screening design is preferred when the objective is
   “screen/main effects”, RSM when “optimize/curvature”, LHS when “space-fill/
   surrogate”.
9. **Response model.** If response data exist:
   - align rows to factor columns;
   - fit an intercept + linear + two-way interaction + squared model by least
     squares (numpy);
   - require at least `p + 2` complete rows;
   - R² and leave-one-out RMSE;
   - optimum by evaluating the fitted model on the feasible grid (or a bounded
     candidate set), not by unconstrained extrapolation;
   - report `optimum_status: estimated_from_fitted_model`; the optimum is chosen
     from the feasible grid, so it stays inside the domain and constraints, with
     a model-based SE/95% CI.
   If numpy is unavailable, the model status is `missing_dependency` and
   `optimum_status` is `not_estimated_missing_dependency`; the design is still
   written. With no data it is `no_data` / `not_estimated_no_data`.
10. **No data, no optimum.** A design point is not a predicted optimum. The report
    and `result.optimum` stay null/unknown until a model is fitted.

### Quality bar

- Every factor domain is finite and explicitly listed.
- Every design point passes all parsed constraints.
- The three plans use the same constraints and budget.
- The recommendation is one version with a stated reason.
- The model/optimum status is consistent: no fitted model → no optimum.
- Cost is arithmetic, not an estimate when price is missing.

## Failure handling

| Situation | Action |
|---|---|
| No factors | `status: empty` |
| Factor without finite domain | `to_confirm`; no enumeration; `partial` |
| Unparseable constraint | report; do not ignore; `partial` |
| No feasible points | `status: partial`; list conflicting constraints |
| Run budget smaller than design | truncate deterministically; disclose |
| No response data | design only; `optimum_status=not_estimated_no_data` |
| Too few response rows (< p+2) | model `insufficient_rows`; no optimum |
| numpy missing | model `missing_dependency`; design still written |
| Cost per run missing | cost unknown; budget unknown |

## Limits

- The design catalogue is small (factorial, CCD, LHS); it is not a D-optimal or
  Bayesian optimizer.
- The information score is a heuristic, not a formal alphabetic optimality.
- Constraint evaluation is on the finite grid, not a continuous proof.
- The response model is quadratic; it is not a Gaussian process or a mechanistic
  model.
- The Skill does not run the experiment or measure the response.

## Minimal synthetic example

`examples/mini_case.json`: 2 continuous factors (temperature 20–80 °C step 10,
pH 5–8 step 0.5) and one categorical factor (catalyst A/B); constraints
`temperature <= 60`, `pH <= 7.5`; run budget 20.

- finite grid enumerated; all points pass constraints;
- 3 designs compared; one recommended;
- next runs written with replicates;
- no response data → `status: no_data`, `optimum_status:
  not_estimated_no_data`, no optimum;
- with `examples/mini_data.csv`, the quadratic model fits the synthetic response
  (R² ≈ 1.0) and reports an in-domain optimum.

A conflicting-constraint case returns `partial` with no feasible points. See
`examples/expected.md`.
