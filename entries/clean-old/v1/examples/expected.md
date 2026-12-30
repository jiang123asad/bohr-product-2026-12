# Expected result — synthetic cleaning fixture

This is an engineering test, not a scientific result. The fixture is
`examples/mini_case.json` + `examples/mini_data.csv`.

## Input

13 synthetic rows, 6 columns (`sample_id`, `site`, `nitrate_mg_L`,
`lead_mg_kg`, `date`, `notes`), with:

- one exact duplicate group;
- one key-level duplicate group;
- one key conflict;
- one `-999` sentinel;
- two censored values (`<0.01`);
- one header unit that needs conversion.

## Expected output

| Item | Expected |
|---|---|
| input rows | 13 |
| duplicate groups | 3 |
| key conflicts | 1 |
| censored values | 2 |
| unit conversions | 1 |
| imputed values | 0 |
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
  "summary": "Cleaned 13 rows ...",
  "counts": {"input_rows": 13, "duplicate_groups": 3, "key_conflicts": 1,
             "censored": 2, "unit_conversions": 1, "imputed": 0,
             "dropped_rows": 3, "retained_rows": 10},
  "output_contract": {"cleaned": "table", "profile": "object", "counts": "object"}
}
```

Exact counts depend on the fixture version; the self-test asserts the numbers
above.
