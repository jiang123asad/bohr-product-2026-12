# Expected result — synthetic cleaning fixture

This is an engineering test, not a scientific result. The fixture is
`examples/mini_case.json` + `examples/mini_data.csv`.

## Input

13 synthetic rows, 8 columns (`sample_id`, `site`, `collection_date`, `pH`,
`nitrate_mg_L`, `lead_ug_L`, `doc`, `note`), with:

- one exact duplicate group (`S-001` twice);
- one near-key duplicate group (`S-002` vs `s 002 `);
- one key conflict (`S-009` with different pH/note);
- one `-999` and one `-9999` missing code, plus `NA`, `ND`, blank and the text
  `missing` in the `note` column;
- two censored values (`<0.5`, `ND`);
- one date-ambiguous value (`02/01/2024`) and one unparseable date
  (`2024-13-40`);
- one pH out of physical range (15.2 > 14) and large lead values above the
  dictionary maximum;
- one unit written in a cell (`12 µg/L`), one scientific-notation number
  (`1.2e2`), one value to convert (`12.5 mg/L`), and one leading/trailing-space
  text value (`s 002 `).

## Expected output (prepare, then finalize with `duplicate_action=drop`)

| Item | Expected |
|---|---|
| input rows | 13 |
| output rows after prepare | 13 (nothing dropped without an explicit rule) |
| missing cells | 5 |
| censored values | 2 |
| duplicate groups | 3 |
| key conflicts | 1 |
| unit conversions | 1 (12.5 mg/L -> 12500 µg/L) |
| outlier cells flagged | 10 |
| physical-bound flags | 3 |
| imputed values | 0 |
| transform records | 13 |
| rows dropped at finalize | 3 |
| retained rows | 10 |

## Expected files

`cleaned.csv`, `profile.json`, `schema_before.json`, `schema_after.json`,
`cleaning_log.csv`, `transform_map.csv`, `censored_values.csv`,
`duplicates.csv`, `dropped_rows.csv`, `quality_report.md`,
`cleaning_plan.json`, `work_order_template.json`, `result.json`.

## Expected result.json (shape)

```json
{
  "case_id": "SYNTH-CLEAN-001",
  "challenge_id": "challenge-a0e888fa",
  "status": "ok",
  "summary": "Profiled 1 table(s), 13 input rows ...",
  "counts": {"input_rows": 13, "output_rows": 13, "dropped_rows": 0,
             "missing_cells": 5, "censored_cells": 2, "duplicate_groups": 3,
             "key_conflicts": 1, "unit_conversions": 1, "outlier_cells": 10,
             "physical_bound_cells": 3, "imputed_cells": 0,
             "transform_records": 13},
  "output_contract": {"profile": "object", "cleaning_log": "array",
                      "counts": "object", "schema_before": "object",
                      "schema_after": "object", "cleaned_data": "array"}
}
```

Exact counts correspond to the bundled fixture; `scripts/selftest.py` asserts
the main counts above.
