# experiment-protocol-builder

Turn an objective into a schedulable protocol with controls, sample-size
arithmetic, resources, timing, risks, safety/ethics confirmations and three
versioned candidate plans.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work
# edit /app/work/protocol_overrides.json
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage finalize
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Python 3.10+; no third-party dependency is required for the baseline.

## Outputs

`protocol.md`, `protocol.json`, `variables.csv`, `controls.csv`, `materials.csv`,
`equipment.csv`, `steps.csv`, `timeline.json`, `sample_size.json`, `risks.csv`,
`stopping_rules.json`, `safety.json`, `data_management.md`, `assumptions.csv`,
`candidates.csv`, `candidate_plans/V*.md`, `result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, method, limits |
| `scripts/run.py` | protocol engine |
| `scripts/validate.py` | independent arithmetic/DAG checks |
| `scripts/selftest.py` | synthetic end-to-end test |
| `scripts/common.py` | shared utilities |
| `references/method.md` | formulas, DAG, candidate rules |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic case and expected result |

## Boundary

Planning only. The Skill does not execute, book, order, approve ethics/safety or
claim a vendor quote. Missing catalogue/price/approval stays missing. A generic
step template must be replaced with the lab SOP.
