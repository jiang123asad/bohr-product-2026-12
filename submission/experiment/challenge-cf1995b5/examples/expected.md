# Expected result — synthetic protocol fixture

Engineering test only; not a real experiment, quote, approval or safety review.

## Fixture

`examples/mini_case.json`:

- objective: compound X vs vehicle in drought-stressed barley;
- 2 arms, factor dose 0/1/10 µM, outcome grain yield g/plant;
- effect size 0.5, SD 1.0, α 0.05, power 0.8;
- 2 materials: one with catalogue SX-001 and price 2.5, one with no catalogue
  and no price;
- 2 equipment items with day rates;
- 6 steps with dependencies;
- one hazard with SDS;
- ethics approved;
- budget 5000.

## Expected

| Item | Expected |
|---|---|
| n per group | 63 |
| total n | 126 |
| method | two-group mean |
| candidate versions | 3 |
| recommended | exactly 1 |
| missing catalogue | vehicle catalogue blank |
| missing price | vehicle price blank; cost unknown/partial |
| timeline | acyclic; 6 steps; critical path present |
| to_confirm items | ≥2 (vehicle catalogue/price) |
| `execution_ready` | false |
| validator | `ok: true` |

## Under-specified case

Objective + two arms only:

- `status: partial`;
- sample size status `assumption_grid`;
- 3×3 sensitivity grid;
- generic step template;
- 3 candidate versions still produced;
- `TO CONFIRM` appears in the protocol.

## Expected files

`protocol.md`, `protocol.json`, `variables.csv`, `controls.csv`, `materials.csv`,
`equipment.csv`, `steps.csv`, `timeline.json`, `sample_size.json`, `risks.csv`,
`stopping_rules.json`, `safety.json`, `data_management.md`, `assumptions.csv`,
`candidates.csv`, `candidate_plans/V1_*.md` ... `V3_*.md`, `result.json`.
