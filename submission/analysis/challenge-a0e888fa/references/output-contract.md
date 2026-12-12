# Output contract — data cleaning

`result.json` always contains the runtime minimum fields:

| Field | Meaning |
|---|---|
| `case_id` | input case id, or `unknown` |
| `challenge_id` | `challenge-a0e888fa` |
| `status` | `ok`, `partial`, `empty` or `error` |
| `output_contract` | the input contract, verbatim |
| `summary` | one-paragraph outcome |
| `artifacts` | path, kind, bytes and SHA-256 for every file written |
| `evidence` | claim → artifact → detail |
| `uncertainty` | unresolved questions and limits |
| `missing` | required inputs that were absent |
| `sources` | input and data paths read |
| `change_records` | timestamped actions and version |
| `validation` | structure check written by the engine; `validate.py` writes `validation.json` |

The recognized contract keys are also exposed at the top level and listed in
`contract_compliance` (`mapped`, `unmapped`, `contract_type`). Unknown keys are
`null`, never invented.

## Main artifacts

### `cleaned.csv` / `cleaned__<table>.csv`

One row per retained input row. Columns are the output names from the schema
map. A `__source_row__` column points back to the raw row number.

### `profile.json`

```json
{
  "tables": [{"source": "...", "rows": 13, "columns": [
    {"name": "nitrate_mg_L", "type": "numeric", "missing": 1, "unique": 10,
     "unit": "mg/L", "min": 0.1, "max": 9.8, "flags": ["unit_from_header"]}
  ]}]
}
```

### `cleaning_log.csv`

`row_id, table, column, before, after, action, rule, source, reason`

`action` is one of `rename`, `unit_convert`, `missing`, `sentinel`, `censored`,
`drop_row`, `duplicate`, `bound`, `type_cast`, `no_change`.

### `transform_map.csv`

`row_id, table, column, original_value, original_unit, target_unit, factor,
offset, converted_value, reversible, rule`

### `censored_values.csv`

`row_id, table, column, raw, bound, unit, censoring, policy, resulting_value`

### `duplicates.csv`

`group_id, class, key, kept_row, duplicate_rows, reason, fields_compared`

### `dropped_rows.csv`

`row_id, table, reason, rule, source`

### `schema_before.json` / `schema_after.json`

Column name, detected type, unit, nullability and source for each table.

### `quality_report.md`

Sections: inventory, profile, decisions, duplicates, censored values, unresolved
issues, row accounting, limits.

### `cleaning_plan.json`

Machine-readable rules: global policy, per-column actions, duplicate key,
censored policy and work-order merge state.

### `work_order_template.json`

Per-column confirmation template for a second pass. Save edits as
`/app/work/work_order.json`; `--stage finalize` merges it.

## Status semantics

- `ok`: at least one table read, cleaned and validated; unresolved items are
  disclosed but not blocking.
- `partial`: a usable table was produced but a required input (dictionary, unit,
  work order) is missing, or some rows/columns remain unresolved.
- `empty`: no table or no data rows.
- `error`: the case file cannot be read or a fatal parse error occurred.

## No silent values

Any output number must be either observed, explicitly declared, or produced by a
documented conversion with its inputs in `transform_map.csv`. `validate.py`
checks that no null was replaced without a log row.
