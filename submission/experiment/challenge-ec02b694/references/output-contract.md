# Output contract — bounded experiment optimization

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`. Recognized contract keys
are aliased at the top level.

## `design.json`

```json
{
  "factors": [{"name": "temperature", "type": "continuous", "unit": "C",
               "values": [20, 30, 40, 50, 60]}],
  "constraints": [{"text": "temperature <= 60", "source": "case"}],
  "feasible_points": 72,
  "plans": [
    {"version": "V1", "label": "screening", "design": "full_factorial",
     "replicates": 1, "n_unique": 18, "n_runs": 18,
     "information_score": 0.71, "cost_known": 900, "duration_days": 5,
     "within_budget_runs": true, "recommended": false,
     "points": [{"temperature": 20, "pH": 5.0, "catalyst": "A"}]}
  ],
  "recommended": "V2",
  "seed": 20261212
}
```

## `design.csv`

`plan, design, run, replicate, <factors>, constraint_ok` — every run of every
plan. It never contains a predicted response.

## `next_runs.csv`

The recommended plan only, in execution order: `plan, run, replicate, <factors>,
note` (`design point` / `include centre point`).

## `constraints_check.csv`

`plan, <factors>, ok, violation` — one row per design point.

## `candidates.csv`

`version, label, design, replicates, n_unique, n_runs, information_score,
cost_known, duration_days, within_budget_runs, recommended, purpose`.

## `response_model.json`

Fitted:

```json
{
  "status": "fitted", "data": "history.csv", "response": "y", "n": 60, "p": 12,
  "terms": {"intercept": 50.0, "temperature": 0.8, "...": 0.0},
  "coefficients": [50.0, 0.8], "r2": 1.0, "adjusted_r2": 1.0,
  "loocv_rmse": 0.02, "residual_sd": 0.01,
  "optimum": {"point": {"temperature": 40, "pH": 6.0, "catalyst": "B"},
              "predicted_response": 71.2, "se": 0.03, "ci95": [71.1, 71.3]},
  "optimum_status": "estimated_from_fitted_model",
  "objective": {"name": "y", "direction": "maximize"},
  "caveat": "Model-based estimate; must be verified experimentally."
}
```

Not fitted: `status` is `no_data`, `insufficient_rows`, `missing_dependency` or
`fit_error`; `optimum` is `null`; `optimum_status` starts `not_estimated_`.

## `optimization.md`

Question, factor domains, constraints, three designs, recommendation and reason,
next runs summary, model status/optimum caveat, limits.

## `plans/V*.md`

One page per version: design, unique points, runs, replicates, purpose, cost,
duration, design point table, statement that no response is predicted until data
are measured.

## `result.json` counts

`factors`, `constraints`, `feasible_points`, `plans`, `design_rows`, `next_runs`,
`model_status`, `optimum_status`, `r2`, `recommended`.

## Status semantics

- `ok`: feasible grid non-empty, 3 plans, model `fitted` or `no_data`.
- `partial`: no feasible points, unparseable constraint, missing domain, or model
  not fitted for a reason other than `no_data`.
- `empty`: no factors.
- `error`: unreadable case.

## No-optimum rule

`optimum` is `null` unless `response_model.status == "fitted"` and
`optimum_status == "estimated_from_fitted_model"`. A design point is never
reported as an optimum.
