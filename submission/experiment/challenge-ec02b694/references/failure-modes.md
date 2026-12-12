# Failure modes — bounded experiment optimization

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No factors | empty factor list | `status: empty` | invent factors |
| Factor without finite domain | no range/levels | `to_confirm`; no enumeration; `partial` | assume 0–100 |
| Unparseable constraint | AST walker rejects | report; do not ignore; `partial` | drop the constraint |
| Unsafe expression | call/attribute/subscript | reject; report | execute arbitrary code |
| No feasible points | filtered grid empty | `status: partial`; list conflicts | clamp points into range |
| Run budget too small | n_unique > budget | truncate deterministically; disclose | drop silently |
| No response data | no data file | `no_data`; optimum null | report a design point as optimum |
| Too few rows | n < p+2 | `insufficient_rows`; no optimum | fit anyway |
| numpy missing | ImportError | `missing_dependency`; design still written | claim a model |
| Fit exception | exception | `fit_error`; no optimum | hide the error |
| Cost per run missing | cost None | cost unknown; budget unknown | estimate a price |
| Categorical outside levels | point check | drop/flag | invent a level |
| LHS non-determinism | seeded RNG | fixed seed; same design | use system randomness |
| Optimum outside domain | grid-based search | cannot happen; point is feasible | unconstrained extrapolation |
| R² looks perfect | synthetic data | report R² + caveat; require verification | call it a validated optimum |

## Escalation

- If constraints conflict, return `partial` and list the conflicting rows; do not
  relax a constraint to manufacture feasible points.
- If a model is requested without data, return the design and an explicit “no
  optimum without data” statement.
- If the fitted optimum sits at a domain boundary, label it a boundary estimate
  and recommend a follow-up design; do not extrapolate.

## Validation failures

`validate.py` exits 1 when:

- a factor has no finite domain or an empty domain;
- a constraint string cannot be parsed;
- `constraints_check.csv` has `ok=False` for a design point;
- three plans are missing or more than one is recommended;
- `n_runs ≠ n_unique × replicates`;
- `known_cost ≠ n_runs × cost_per_run` when a price exists;
- `optimum` is non-null without a fitted model;
- `response_model.status == "fitted"` without R²/terms;
- the contract changed.
