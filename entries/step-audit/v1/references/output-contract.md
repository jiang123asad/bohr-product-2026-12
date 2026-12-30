# Output contract — reproducible multistep analysis

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `anomalies`, `sources`, `change_records`, `validation`, plus
`pipeline`, `claim_ledger`, `counts`, `analysis`, `test`, `figure`, `manifest`,
`ingest`, `clean_summary`, `cleaned_data`, `contract_checklist` and `audit`.
Recognized contract keys are aliased at the top level; unknown keys are kept
with `null` and listed in `contract_compliance.unmapped` and in
`contract_checklist` (`ok: false`), which downgrades `status` to `partial`.

## `contract_checklist.json` (and `result.contract_checklist`)

```json
{
  "entries": [
    {"field": "pipeline", "expected_type": "dict", "mapped_to": "pipeline",
     "present": true, "actual_type": "dict", "empty": false, "ok": true, "note": ""},
    {"field": "cleaned_data", "expected_type": "str", "mapped_to": "cleaned_data",
     "present": true, "actual_type": "str", "empty": false, "ok": true, "note": ""}
  ],
  "summary": {"total": 2, "ok": 2, "failed": 0, "empty": 0, "unmapped": 0,
              "failed_fields": [], "unmapped_fields": []}
}
```

Type vocabulary: `object`/`dict`/`map`/`mapping`/`json` → `dict`;
`array`/`list`/`table`/`rows`/`records` → `list`; `string`/`text`/`markdown`/
`path`/`file` → `str`; `number`/`float` → `number` (an `int` also passes);
`integer`/`int` → `int`; `boolean`/`bool` → `bool`; `any` → any non-null value.
A field that is present but `[]`, `{}` or `""` is recorded in `empty` (warning,
not a hard failure).

## `pipeline.json`

```json
{
  "seed": 20261212,
  "status": "ok",
  "nodes": [
    {"id": "ingest", "order": 0, "status": "completed", "depends_on": [],
     "inputs": ["mini_step.csv"], "outputs": ["intermediate/00_ingest.json"],
     "input_files": [{"path": "mini_step.csv", "sha256": "...", "bytes": 631, "exists": true}],
     "output_files": [{"path": "intermediate/00_ingest.json", "sha256": "...", "bytes": 1234, "exists": true}],
     "detail": "31 rows x 4 columns", "duration_s": 0.01}
  ],
  "edges": [{"from": "ingest", "to": "clean"}]
}
```

Node status: `completed`, `skipped`, `blocked`, `failed`, `partial`.
The graph must be acyclic and every edge endpoint must be a node id.

## `claim_ledger.json`

```json
{
  "claims": [
    {"claim_id": "C001", "section": "Data",
     "text": "The input table contains 31 rows and 4 columns.",
     "value": 31, "unit": "rows", "source": "intermediate/00_ingest.json",
     "locator": "rows", "method": "direct count",
     "checks": [
       {"artifact": "intermediate/00_ingest.json", "locator": "rows", "value": 31, "unit": null, "sig": 4, "token": "31"},
       {"artifact": "intermediate/00_ingest.json", "locator": "n_columns", "value": 4, "unit": null, "sig": 4, "token": "4"}
     ],
     "check_results": [{"artifact": "...", "locator": "...", "resolved": 31, "ok": true}],
     "status": "supported", "verification": "2/2 locator checks resolved",
     "report_line": "- The input table contains 31 rows and 4 columns. [C001]"}
  ],
  "unsupported": [],
  "supported": 18,
  "total": 18
}
```

Every `[Cxxx]` in `report.md` must be in `claims` with `status: supported`.
Every number in a claim `text` (outside backticked identifiers) must equal the
`token` of one of its checks. `unsupported` claims are listed in `missing`,
`anomalies` and `uncertainty`, and the report contains a
`## Unsupported or unverified statements` section.

## `run_manifest.json`

`seed`, `started_at`, `duration_s`, `python`, `platform`, `versions`
(`numpy`, `scipy`, `matplotlib`, `skill`), `inputs` (path + SHA-256),
`node_status`, `command` (`input`, `out`, `stage`, `outcome`, `group`), `caveats`.

## `audit_report.json`

`challenge_id`, `contract_checklist`, `claims` (`total`, `supported`,
`unsupported`, `checks_total`, `checks_resolved`, `issues`), `pipeline`
(`nodes`, `edges`, `acyclic`, `lineage_ok`, `issues`), `reconciliation`
(`ok`, per-item `items`, `issues`), `units` (`outcome_unit`, `status`,
`claims_with_units`, `checks_with_units`, `issues`), `evidence`
(`entries`, `supported_claims`, `covered`), `summary` (`ok`, `checks_total`,
`checks_failed`, `warnings_total`, `errors`, `warnings`, `status`),
`errors`, `warnings`. `audit.py` exits 1 when `summary.ok` is false.

## `intermediate/`

| File | Content |
|---|---|
| `00_ingest.json` | source, source_sha256, source_bytes, table, rows, columns, n_columns, column_profile, unit_table, reader_notes, candidate_tables, selected_rule |
| `01_cleaned.csv` | deduplicated analysis table, first column `__source_row` (unique original row id), no imputed values |
| `02_clean_summary.json` | input_rows, duplicate_rows_removed, rows_after_dedup, outcome, group, selection{outcome_source, group_source, task_outcome, task_group, task_snippet, overrides}, outcome_unit, complete_outcome_rows, missing_outcome_rows, missing_outcome_kinds, outlier_policy, outliers{method, rule, threshold, n_screened, n_flagged, flagged[{source_row, value, score}], policy}, cleaned_csv |
| `03_analysis.json` | performed, reason, outcome, group, outcome_unit, alpha, exploratory, selection, normality[{group, p, normal}], descriptives[], groups, test, associations[{column, n_pairs, spearman_rho, p}], associations_screened, association_method |
| `04_test.json` | test object: method, statistic, df, p, ci_level, ci, mean_diff / median_diff, cohens_d / rank_biserial / eta_squared / epsilon_squared, or `{}` |
| `05_figure_spec.json` | chart, rendered, n, dpi, outcome, group, unit, x, y, error_bars, groups (bar) or association (scatter), trend_line, files, reason |

## `report.md`

- `Case \`<case_id>\`.` header line.
- Sections in order: Data, Cleaning, Analysis, Anomalies, Figure, Limitations.
- Every result sentence is a `- ... [Cxxx]` claim line copied from the ledger.
- `## Unsupported or unverified statements` lists withheld claim ids and reasons.
- `## Explicit limits` lists `- (limit) ...` lines.

## `figure.svg` / `figure.png`

Editable-text SVG (labels include unit and n) and 300 dpi PNG. Absent only when
the `visualise` node is not `completed`; `05_figure_spec.json` is still written
with `rendered: false` and a `reason`.

## Status semantics

- `ok`: all nodes completed, no claim withheld, every contract field ok, audit ok.
- `partial`: a node skipped/blocked, a dependency missing, a claim withheld, a
  contract field failed, or the audit reported an error.
- `empty`: no readable table.
- `error`: unreadable case file or fatal ingest error (exit code 2).

## Determinism

Same input + same seed → identical `01_cleaned.csv` and identical claim
text/value/tokens. Timestamps and durations in the manifest/pipeline are
expected to differ. `audit_report.json` is deterministic for the same files.
