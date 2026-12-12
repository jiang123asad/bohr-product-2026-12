# bounded-experiment-optimizer

Design a constrained experiment over finite factor domains, or fit a quadratic
response surface when measured data exist. No data, no optimum.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Python 3.10+; `numpy` is optional and needed only for response-model fitting.

## Outputs

`optimization.md`, `design.json`, `design.csv`, `next_runs.csv`,
`constraints_check.csv`, `candidates.csv`, `response_model.json`, `plans/V*.md`,
`result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, method, limits |
| `scripts/run.py` | domain enumeration, designs, model |
| `scripts/validate.py` | domain/constraint/arithmetic/model checks |
| `scripts/selftest.py` | synthetic design + data test |
| `scripts/common.py` | shared utilities |
| `references/method.md` | enumeration, constraints, designs, model |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic case/data and expected result |

## Boundary

Small design catalogue; heuristic information score; constraints checked on a
finite grid; quadratic model only. The optimum is a model-based estimate inside
the sampled domain and must be verified experimentally.
