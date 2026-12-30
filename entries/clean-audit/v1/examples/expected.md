# Expected result — synthetic cleaning fixture

This is an engineering test, not a scientific result. The fixture is
`examples/mini_case.json` + `examples/mini_data.csv`.

## Input

13 synthetic rows, 8 columns (`sample_id`, `site`, `collection_date`, `pH`,
`nitrate_mg_L`, `lead_ug_L`, `doc`, `note`), with:

- one exact duplicate group (`S-001` twice);
- one near-key duplicate group (`S-002` vs `s 002 `);
- one key conflict (`S-009` with different pH/note);
- one `-999` and one `-9999` declared missing code, plus `NA`, `ND`, blank and
  the text `missing` in the `note` column;
- two censored values (`<0.5`, `ND`);
- one date-ambiguous value (`02/01/2024`) and one unparseable date
  (`2024-13-40`);
- one pH out of physical range (15.2 > 14) and large lead values above the
  dictionary maximum;
- one unit written in a cell (`12 µg/L`), one scientific-notation number
  (`1.2e2`), one value to convert (`12.5 mg/L`), and one leading/trailing-space
  text value (`s 002 `).

## Expected output (example commands without `--task`)

| Item | Expected |
|---|---|
| input rows | 13 |
| output rows after prepare | 13 (nothing dropped without an explicit rule) |
| missing cells | 5 |
| censored values | 2 |
| duplicate groups | 3 |
| key conflicts | 1 |
| unit conversions | 1 (12.5 mg/L -> 12500 µg/L) |
| date normalized / ambiguous / unparsed | 3 / 1 / 1 |
| text normalized (trim + numeric format) | 2 |
| unit-in-cell | 1 |
| outlier cells flagged | 10 |
| physical-bound flags | 3 |
| imputed values | 0 |
| transform records | 13 |
| before_after rows / row_trace rows | 104 / 13 |
| unresolved items / blocking (prepare) | 12 / 3 |
| rows dropped at finalize (`duplicate_action=drop`) | 2 (exact + near_key) |
| rows retained at finalize | 11 (key-conflict pair kept) |
| unresolved items / blocking (finalize) | 10 / 3 |
| contract fields ok | 10 / 10 |

Blocking items are the unparseable date, the key conflict and the imputation
request with no method; the ambiguous date, physical-bound flags, per-column
outlier summaries and duplicate groups are review items (`blocking=no`). If a
task text explicitly says "do not impute", the imputation item is dropped from
unresolved (11 items at prepare, 9 at finalize).

## Expected files

`cleaned.csv`, `profile.json`, `schema_before.json`, `schema_after.json`,
`cleaning_log.csv`, `transform_map.csv`, `before_after.csv`, `row_trace.csv`,
`censored_values.csv`, `duplicates.csv`, `dropped_rows.csv`,
`unresolved_items.csv`, `contract_checklist.json`, `audit_report.json`,
`quality_report.md`, `cleaning_plan.json`, `work_order_template.json`,
`result.json`.

## Expected result.json (shape)

```json
{
  "case_id": "SYNTH-CLEAN-001",
  "challenge_id": "challenge-a0e888fa",
  "status": "ok",
  "summary": "Profiled 1 table(s), 13 input rows ...",
  "counts": {"input_rows": 13, "output_rows": 11, "dropped_rows": 2,
             "missing_cells": 5, "censored_cells": 2, "duplicate_groups": 3,
             "key_conflicts": 1, "unit_conversions": 1, "imputed_cells": 0,
             "before_after_rows": 104, "row_trace_rows": 13,
             "unresolved_items": 10, "unresolved_blocking": 3,
             "contract_fields": 10, "contract_fields_ok": 10},
  "contract_checklist": {"entries": [], "summary": {"total": 10, "ok": 10, "failed": 0}},
  "audit_report": {"ok": true, "contract_ok": true, "recount_ok": true},
  "output_contract": {"profile": "object", "cleaning_log": "array", "counts": "object"}
}
```

Exact counts correspond to the bundled fixture; the self-test asserts the
prepare/finalize numbers above plus the unit conversion, censored blank, true
zero, physical-bound flag, trace rows, unresolved key conflict and audit status.
