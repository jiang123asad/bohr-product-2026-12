# Output contract — reproducible multistep analysis

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`. Recognized contract keys
are aliased at the top level; unknown keys are `null`.

## `pipeline.json`

```json
{
  "seed": 20261212,
  "status": "ok",
  "nodes": [
    {"id": "ingest", "status": "completed", "depends_on": [],
     "inputs": [], "outputs": ["intermediate/00_ingest.json"], "duration_s": 0.01}
  ],
  "edges": [{"from": "ingest", "to": "clean"}]
}
```

Node status: `completed`, `skipped`, `blocked`, `failed`, `partial`.

## `claim_ledger.json`

```json
{
  "claims": [
    {"id": "C001", "text": "...", "value": 12.4, "artifact": "intermediate/03_analysis.json",
     "locator": "groups.treatment.mean", "status": "supported"}
  ],
  "unsupported": [
    {"id": "C004", "reason": "locator not found: groups.control.mean"}
  ]
}
```

Every `[Cxxx]` in `report.md` must be in `claims` with `status: supported`.

## `run_manifest.json`

`seed`, `started_at`, `finished_at`, `duration_s`, `python`, `platform`,
`versions` (`numpy`, `scipy`, `matplotlib`), `inputs` (path + SHA-256),
`command`, `node_status`.

## `intermediate/`

| File | Content |
|---|---|
| `00_ingest.json` | path, hash, sheet, rows, columns, types, missing |
| `01_cleaned.csv` | analysis table with `__source_row__` and no imputed values |
| `02_clean_summary.json` | duplicate count, rows kept, complete-case count, columns |
| `03_analysis.json` | per-group descriptives and overall summary |
| `04_test.json` | test name, statistic, df, p, effect size, CI, n, or skip reason |
| `05_figure_spec.json` | chart type, x/y/group, unit, n, uncertainty |

## `report.md`

- Data and methods paragraph.
- Results paragraphs, each result sentence carrying `[Cxxx]`.
- “What was not done” section listing skipped/blocked nodes and unsupported
  claims.
- No result sentence without a ledger entry.

## `figure.svg` / `figure.png`

Editable text SVG with units/n in labels; PNG at 300 dpi. Absent when
matplotlib is missing; `05_figure_spec.json` still exists.

## Status semantics

- `ok`: all nodes completed and all claims supported.
- `partial`: a node skipped/blocked, a dependency missing, or a claim withheld.
- `empty`: no readable table.
- `error`: unreadable case file or fatal ingest error.

## Determinism

Same input + same seed → identical `01_cleaned.csv` and `claim_ledger.json`.
Timestamps and durations in the manifest are expected to differ.
