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
| timeline | acyclic; 6 steps; 126-sample workload; 17.12 working days; S01→S06 critical path |
| to_confirm items | ≥2 (vehicle catalogue/price) |
| `execution_ready` | false |
| design ledger | linked hypothesis → variables → controls → sample → steps → decision → risks |
| feedback | `awaiting_measurements`; no implicit optimizer recommendation |
| preflight | structurally valid; open confirmations disclosed |
| contract self-check | `contract_compliance.ok: true`; every declared field checked with type/path/status |
| parameter provenance | 12 rows per candidate (36 total); V2 total n = 63 × 2 × 2 = 252 |
| risks/alternatives | 6 risk rows mirrored by 6 alternatives; 2 plan fallbacks (V2 → V1/V3) |
| exceptions/uncertainties | 0 exceptions; ≥2 open uncertainties; 2 missing material inputs |
| declared zero duration | S04 remains `0`, not blank |
| validator | `ok: true` |
| reproduction script | `examples/reproduce.py` passes 13 invariant checks |

## Under-specified case

Objective + two arms only:

- `status: partial`;
- sample size status `assumption_grid`;
- 3×3 sensitivity grid;
- generic step template;
- 3 candidate versions still produced;
- `TO CONFIRM` appears in the protocol;
- separate missing/uncertainty registers list steps, effect size/SD, budget,
  hazards and approvals. 

## Reproduction command

```bash
python -X utf8 -B examples/reproduce.py
# or: python -X utf8 -B examples/reproduce.py --out ./example_run
```

The script prints the exact `run.py` and `validate.py` commands, writes all
artifacts, checks the table above and exits nonzero if any invariant fails.

## Synthetic finalize and negative regressions

The self-test also verifies:

- a reasoned budget/measurement override produces two exact diffs, original and
  effective hashes, native change records and a conclusion-scope statement;
- a complete, in-domain, unit-compatible, QC-passed measurement is accepted;
- no optimized next configuration is invented;
- a finalize change without reason/evidence/conclusion scope fails independent validation;
- duplicate step IDs and a dependency cycle are detected without crashing;
- an out-of-domain, unit-incompatible, QC-failed and incomplete measurement is rejected;
- automation without simulation evidence never claims a pass;
- the simulation adapter returns nonzero and writes honest error evidence for a
  missing protocol file.

`finalist_regression.py` adds 55 focused checks for strict scalar rejection,
explicit percent/fraction and molarity/length units, per-sample scheduling,
execution-order critical paths, actual measurement source pointers,
evidence-linked revisions, output-contract type/enum/nested self-checks,
candidate provenance and risk/alternative separation.

These are engineering fixtures only, not biological measurements, formal cases,
approvals, robot runs or benchmark results.

## Expected files

`protocol.md`, `protocol.json`, `effective_case.json`, `variables.csv`, `controls.csv`, `materials.csv`,
`equipment.csv`, `steps.csv`, `timeline.json`, `sample_size.json`, `risks.csv`,
`stopping_rules.json`, `risks_and_alternatives.json`, `alternatives.csv`,
`candidate_provenance.csv`, `exceptions_and_uncertainties.json`, `exceptions.csv`,
`uncertainties.csv`, `missing_inputs.csv`, `safety.json`, `data_management.md`,
`assumptions.csv`, `candidates.csv`, `design_ledger.json`, `feedback_loop.json`,
`revision_log.json`, `revision.md`, `preflight.json`, `preflight.md`,
`candidate_plans/V1_*.md` ... `V3_*.md`, `result.json`.
