# experiment-feasibility-review

Desk review of three experiment-plan versions against a prospective resource,
price and booking contract, with seven scored categories and executable blockers.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Python 3.10+; no third-party dependency required.

## Outputs

`review.md`, `review.json`, `feasibility_matrix.csv`, `resource_status.csv`,
`budget.csv`, `blockers.csv`, `scorecard.csv`, `result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, rubric, limits |
| `scripts/run.py` | plan/contract parsing, scoring, blockers |
| `scripts/validate.py` | seven-category/arithmetic checks |
| `scripts/selftest.py` | synthetic 3-plan test |
| `scripts/common.py` | shared utilities |
| `references/method.md` | matching, scoring, decision rules |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic case and expected result |

## Boundary

The contract is prospective: not a vendor quote, confirmed booking or safety/
ethics approval. The review does not authorise execution. Free-text parsing is
conservative; omitted requirements become `unknown`, which may under-score a
plan.
