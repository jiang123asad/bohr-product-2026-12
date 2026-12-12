# Expected result — synthetic multistep fixtures

Engineering test only; not a scientific result.

## Fixtures

- `examples/mini_case.json` + `examples/mini_step.csv`: 31 rows, two groups,
  one exact duplicate.
- `examples/mini_nogroup_case.json` + `examples/mini_nogroup.csv`: no group
  column, to exercise the stop rule.

## Expected — grouped case

| Item | Expected |
|---|---|
| input rows | 31 |
| after exact dedup | 30 |
| complete cases | 28 |
| DAG steps | 5/5 completed |
| claims | all report claims supported |
| cleaned data deterministic | identical across two runs |
| claim ledger deterministic | identical across two runs |
| validator | `ok: true` |

Files: `report.md`, `pipeline.json`, `claim_ledger.json`, `run_manifest.json`,
`intermediate/00_ingest.json` ... `05_figure_spec.json`, `figure.svg`,
`figure.png`, `result.json`.

## Expected — no-group case

| Item | Expected |
|---|---|
| status | `partial` |
| analyse node | `skipped` |
| test | not run; reason recorded |
| report | explicitly says no group comparison was possible |
| claims | only supported descriptive claims remain |

## Claim ledger shape

```json
{
  "claims": [
    {"id": "C001", "text": "The treatment group mean was ...", "value": 12.4,
     "artifact": "intermediate/03_analysis.json", "locator": "groups.treatment.mean",
     "status": "supported"}
  ],
  "unsupported": []
}
```

The exact values depend on the synthetic fixture; `selftest.py` checks the row
counts, completed steps, claim support, determinism and the no-group stop rule.
