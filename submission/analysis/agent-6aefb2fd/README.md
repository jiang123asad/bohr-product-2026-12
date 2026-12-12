# reproducible-multistep-analysis

A small, auditable analysis pipeline: `ingest -> clean -> analyse -> visualise
-> report`, with a fixed seed, intermediate artifacts and a claim ledger.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --seed 20261212
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Python 3.10+; `numpy`, `scipy` and `matplotlib` are optional. If a dependency or
a required column is missing, the dependent node is skipped/blocked and the
report says so; it is not filled with prose.

## What is written

`report.md`, `pipeline.json`, `claim_ledger.json`, `run_manifest.json`,
`intermediate/00_ingest.json` ... `05_figure_spec.json`, `figure.svg/png` (when
available), `result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, DAG, workflow, method, limits |
| `scripts/run.py` | pipeline engine |
| `scripts/validate.py` | DAG/claim/seed checks |
| `scripts/selftest.py` | synthetic end-to-end test |
| `scripts/common.py` | readers/parsers/result builder |
| `references/method.md` | node contracts and claim verification |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | stop/skip behavior |
| `examples/` | synthetic fixtures and expected result |

## Boundary

One table, one primary outcome, one design. No imputation, no complex mixed
models, no causal identification. Claim verification checks locators, not
scientific validity.
