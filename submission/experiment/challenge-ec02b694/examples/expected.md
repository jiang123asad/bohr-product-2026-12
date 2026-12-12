# Expected result — synthetic bounded-optimization fixtures

Engineering test only; not a real process or response surface.

## Fixtures

- `examples/mini_case.json` — temperature 20–80 °C step 10, pH 5–8 step 0.5,
  catalyst A/B; constraints `temperature <= 60`, `pH <= 7.5`; budget 20 runs,
  cost 50/run, fixed 200 USD, 2 h/run, 4 runs/day.
- `examples/mini_data.csv` — synthetic response with a quadratic temperature
  effect, quadratic pH effect and a catalyst offset.

## Expected — design only

| Item | Expected |
|---|---|
| feasible grid | >0 |
| design points | all `constraint_ok=true` |
| plans | 3 |
| recommended | exactly 1 |
| `n_runs` | `n_unique × replicates` |
| cost | known and equal to runs × 50 when within budget |
| `response_model.status` | `no_data` |
| `optimum` | `null` |
| `optimum_status` | `not_estimated_no_data` |
| `design.csv` | no “predicted” column |
| validator | `ok: true` |

## Expected — with response data

| Item | Expected |
|---|---|
| model status | `fitted` |
| R² | >0.95 |
| optimum status | `estimated_from_fitted_model` |
| optimum point | inside temperature ≤60, pH ≤7.5, catalyst A/B |
| predicted response | present with SE/CI |
| caveat | model estimate, verify experimentally |

## Conflict case

Constraints `temperature >= 90` and `temperature <= 60`:

- `feasible_points == 0`;
- `status: partial`;
- no optimum;
- report lists the conflicting constraints.

## Expected files

`optimization.md`, `design.json`, `design.csv`, `next_runs.csv`,
`constraints_check.csv`, `candidates.csv`, `response_model.json`,
`plans/V1_*.md` ... `V3_*.md`, `result.json`.

The actual recommended version depends on the information score and budget; the
self-test checks that one version is recommended, not which.
