# experiment-feasibility-review

Desk review of three experiment-plan versions against a prospective resource,
price and booking contract, with seven scored categories and executable blockers.

## Run

```bash
python -X utf8 -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python -X utf8 -B scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
python -X utf8 -B scripts/selftest.py
python -X utf8 -B scripts/test_rules.py
```

Python 3.10+; standard library only; deterministic and offline.

## Outputs

`review.md`, `review.json`, `feasibility_matrix.csv`, `resource_status.csv`,
`budget.csv`, `blockers.csv`, `scorecard.csv`, `risk_register.csv`, `gaps.csv`,
`uncertainty.csv`, `contract_checklist.json`, `result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, rubric, limits |
| `scripts/run.py` | plan/contract parsing, quantity/time/cost rules, scoring, blockers, gaps |
| `scripts/validate.py` | independent checks: contract fields, score/decision arithmetic, quantity/risk/parameter invariants |
| `scripts/selftest.py` | two synthetic fixtures (core case and quantity/risk case) + no-contract case |
| `scripts/test_rules.py` | pure-function tests for domains, units, negation, risk grading |
| `scripts/common.py` | shared utilities, contract-field self-check, artifact hashing |
| `references/method.md` | matching, quantity/throughput, scoring, decision rules |
| `references/output-contract.md` | artifact schema and field self-check |
| `references/failure-modes.md` | failure handling |
| `examples/mini_case.json` | synthetic core fixture |
| `examples/mini_case_quantity.json` | synthetic quantity/unit/throughput/risk fixture |
| `examples/expected.md` | exact synthetic expectations and repro commands |

## Boundary

The contract is prospective: not a vendor quote, confirmed booking or safety/
ethics approval. The review does not authorise execution. Free-text parsing is
conservative; omitted requirements become `unknown`, which may under-score a
plan.
