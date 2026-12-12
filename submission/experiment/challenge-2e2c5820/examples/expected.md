# Expected result — synthetic feasibility fixture

Engineering test only; the contract is prospective, not a real quote, booking or
approval.

## Fixture

`examples/mini_case.json`: 3 plans + 6 contract rows.

- **V1**: minimum, vehicle/randomised controls, no positive control, ethics
  pending (30 d), 30/group, 5 d, budget 3000.
- **V2**: confirmatory, vehicle + positive + randomised/blocked, 60/group, 7 d,
  budget 6000, ethics approved.
- **V3**: high-information, LC-MS, 120/group, 12 d, temperature 90 °C (range
  20–80), budget 8000.
- Contract: plate reader available, LC-MS missing, compound X procure (14 d),
  vehicle available, samples 80, ethics approved.

## Expected

| Plan | Expected decision | Why |
|---|---|---|
| V1 | `conditionally_feasible` | no positive control; ethics pending |
| V2 | `feasible`, recommended | all seven categories pass |
| V3 | `not_feasible` | LC-MS missing, 120 > 80 samples, temperature out of range |

Other expectations:

- exactly one `recommended=true`;
- every plan has 7/7 categories;
- LC-MS status `missing`, not `available`;
- V3 sample shortfall appears as a blocker;
- finish = start + duration for each plan;
- known cost equals the sum of known line items;
- review states “not an approval”/“not a vendor quote”;
- validator `ok: true`.

## No-contract case

One plan, empty contract:

- `status: partial`;
- no plan `feasible`;
- all resources `unknown`;
- uncertainty says availability is entirely unknown.

## Expected files

`review.md`, `review.json`, `feasibility_matrix.csv`, `resource_status.csv`,
`budget.csv`, `blockers.csv`, `scorecard.csv`, `result.json`.
