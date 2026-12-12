# Method — bounded experiment optimization

## 1. Factor domains

Each factor must yield a finite list of values:

- `range`/`min`/`max` + `step` → `arange(min, max+step/2, step)`;
- explicit `levels`/`values`;
- categorical levels only.

No domain → the factor is `to_confirm`; enumeration is not attempted and the
result cannot be `ok`.

## 2. Constraint evaluation

Constraints may be:

- strings: `temperature + 10*pH <= 110`, `catalyst <= 4`;
- dicts: `{"lhs": "X", "op": "<=", "rhs": 10}` or
  `{"factor": "temperature", "op": "<=", "value": 60}`.

Strings are parsed with `ast.parse(mode="eval")` and walked by an allow-list:

```
Expression, BoolOp(And/Or), UnaryOp(Not/USub/UAdd), BinOp(Add/Sub/Mult/Div),
Compare(Eq/NotEq/Lt/LtE/Gt/GtE), Constant(int/float), Name(factor or pi/e)
```

Attribute access, calls, subscripts, comprehensions, imports and unknown names
raise `ConstraintError`. An unparseable constraint is reported; the review never
pretends the point is feasible.

## 3. Feasible grid

```
grid = [dict(zip(factor_names, combo)) for combo in product(*domains)]
grid = [p for p in grid if all(constraint_ok(p))]
```

If the grid exceeds `max_grid` (default 200,000), a deterministic seed-based
subsample is used and the count is disclosed. `feasible_points == 0` → `partial`.

## 4. Designs

**Screening**

- `k = len(continuous)`;
- `k <= 4`: full `2^k` at domain endpoints;
- `k > 4`: half-fraction, last column = parity of the first `k-1`;
- categorical factors crossed at their first/last level;
- add the centre point;
- purpose: main effects.

**RSM (face-centred CCD)**

- `2^k` corners at endpoints;
- `2k` axial points at the face centres (`±1` on one factor, 0 on the others);
- 3 centre points;
- categorical levels crossed;
- purpose: quadratic response surface.

**LHS**

- for each continuous factor, shuffle `0..n-1`, place one point per stratum with
  a seeded jitter;
- categorical levels drawn from a seeded RNG;
- purpose: space-filling design / surrogate screening.

All points are filtered by the constraints; the dropped count is recorded. A run
budget truncates unique points deterministically (kept in generation order), and
the actual run count is reported.

## 5. Replicates, cost, duration

```
n_runs = n_unique × replicates
known_cost = n_runs × cost_per_run        (only if cost_per_run is given)
duration_days = ceil(n_runs / capacity_per_day)
within_budget_runs = n_runs <= run_budget
```

Missing `cost_per_run` → `known_cost=None`; the budget comparison is unknown.

## 6. Information score

A transparent heuristic in [0,1]:

```
unique_component = min(1, n_unique / max_points)
coverage = mean over factors of (distinct levels used / domain size)
centre_bonus = 0.1 if centre/axial points present else 0
score = 0.5*unique_component + 0.4*coverage + centre_bonus
```

It ranks designs; it is **not** D-optimality, I-optimality or a power calculation.

## 7. Recommendation

Highest information score that satisfies the run budget; tie-break fewer runs.
If the objective text mentions “screen”, the screening design gets a preference;
“optimi*”/“response surface” prefers RSM; “space-fill”/“surrogate” prefers LHS.
The preference only breaks near-ties; the score remains visible.

## 8. Response model

Only when a response table is supplied and readable:

1. match factor columns and a numeric response column;
2. keep rows satisfying the constraints;
3. build terms: intercept, each factor, each pair interaction, each squared
   continuous factor, categorical dummies;
4. require `n >= p + 2`; otherwise `insufficient_rows`;
5. fit by `numpy.linalg.lstsq` (pseudo-inverse);
6. compute R², adjusted R², LOOCV RMSE, residual SD;
7. evaluate the fitted model on the feasible grid;
8. pick max/min according to the objective direction and weights;
9. report `optimum.point`, `predicted_response`, `se`, `ci95`;
10. `optimum_status = estimated_from_fitted_model`.

No data → `status=no_data`, `optimum=null`,
`optimum_status=not_estimated_no_data`. Missing numpy →
`missing_dependency` / `not_estimated_missing_dependency`.

The optimum is a model estimate inside the sampled domain; it is not a measured
result and the report says it must be verified.

## 9. Determinism

The only randomness is the LHS, seeded with `SEED=20261212`. Domain order,
constraint order and model terms are deterministic. Two runs produce the same
design and model.
