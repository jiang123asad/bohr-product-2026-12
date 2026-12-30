# Output contract — data cleaning

`result.json` always contains the runtime minimum fields:

| Field | Meaning |
|---|---|
| `case_id` | input case id, or `unknown` |
| `challenge_id` | `challenge-a0e888fa` |
| `status` | `ok`, `partial`, `empty` or `error` |
| `output_contract` | the input contract, verbatim |
| `summary` | one-paragraph outcome |
| `counts` | row/cell counts, normalization counts and unresolved totals |
| `artifacts` | path, kind, bytes and SHA-256 for every file written |
| `evidence` | claim → artifact → detail |
| `uncertainty` | unresolved questions and limits |
| `missing` | required inputs that were absent; per-column missingness |
| `sources` | input and data paths read with SHA-256 |
| `change_records` | timestamped actions and version |
| `validation` | structure check written by the engine; `validate.py` writes `validation.json` |
| `contract_compliance` | `mapped`, `unmapped`, `contract_type` for contract keys |
| `contract_checklist` | per-field checklist: expected type, mapped target, present, actual type, ok, artifact |
| `audit_report` | audit summary: ok, contract_ok, recount_ok, unresolved totals |
| `unresolved_items` | list of unresolved/uncertain items (also `unresolved_items.csv`) |
| `before_after` | first 200 rows of `before_after.csv`; `before_after_truncated` gives the remainder |
| `row_trace` | first 200 rows of `row_trace.csv`; `row_trace_truncated` gives the remainder |
| `before_after_mode` | `full` or `changed_only` (large-table fallback) |

The recognized contract keys are also exposed at the top level and listed in
`contract_compliance` (`mapped`, `unmapped`, `contract_type`). Aliases include
`cleaned` / `cleaned_data` / `cleaned_table` → `tables`, `unresolved` →
`unresolved_items`, `before_after`, `row_trace`, `contract_checklist`,
`audit_report`. Unknown keys are `null`, never invented; a missing or
wrongly-typed contract field fails `contract_checklist.json`.

## Main artifacts

### `cleaned.csv` / `cleaned__<table>.csv`

One row per retained input row. Columns are the output names from the schema
map. `__record_id` identifies the row, `__source_row` points back to the raw row
number, and `__qc_flags` lists the QC flags.

### `before_after.csv`

`record_id, table, source_row, column, source_column, raw_value, clean_value,
changed, kind, rule, qc_flags, row_status`

One row per input row and output column (`changed=yes/no`), including rows later
dropped (`row_status=dropped`). When `input_rows * columns > 300000` only
changed cells are written (`before_after_mode=changed_only`). This is the direct
row-level before/after evidence; every `transform_map.csv` record has a
matching row.

### `row_trace.csv`

`record_id, table, source_row, row_status, drop_reason, qc_flags, changed_cells,
changed_columns, rules, raw_sha256, clean_sha256`

One row per input row, kept or dropped, with hashes of the raw row and the
cleaned row.

### `profile.json`

```json
{
  "tables": [{"table": "mini_data", "source": "...", "rows": 13, "columns": [
    {"name": "nitrate_mg_L", "display_name": "nitrate", "unit": "mg/l",
     "inferred_type": "number", "n": 13, "missing": 3, "missing_rate": 0.2308,
     "censored": 1, "numeric": 9, "unique": 6, "true_zeros": 1,
     "target_unit": "mg/l", "physical_range": [0.0, 1000.0]}
  ]}],
  "data_dictionary": {}
}
```

### `cleaning_log.csv`

`log_id, table, column, issue, action, rule, rows, row_ids,
row_ids_truncated, detail, reversible, before, after`

`issue` includes missing/sentinel/censored, `unit_converted`,
`unit_incompatible`, `unit_in_cell`, `date_unparsed`, `date_ambiguous`,
`non_numeric`, `outlier`, `physical_bound`, `negative_value`, `whitespace`,
`numeric_format`, `mojibake`. `rows` is the count for that issue/column.

### `transform_map.csv`

`record_id, table, column, raw, clean, rule, kind, reversible, inverse,
from_unit, to_unit`

`kind` is one of `missing_to_null`, `unit_conversion`, `unit_in_cell`,
`date_normalized`, `text_trimmed`, `encoding_repair`,
`numeric_format_normalized`, `censored_substitution`.

### `censored_values.csv`

`record_id, column, raw, bound, unit, kind, rule`

### `duplicates.csv`

`group_id, table, kind, record_ids, suggested_keep, key_columns,
key_normalized, conflicting_columns, rule`

`kind` is `exact`, `near_key`, `key_duplicate` or `key_conflict`.

### `dropped_rows.csv`

`record_id, table, source_row, reason, row`

### `unresolved_items.csv`

`item_id, kind, table, column, record_id, detail, current_state,
needed_confirmation, blocking, rule`

Kinds include `unit_incompatible`, `unit_missing`, `date_unparsed`,
`date_ambiguous`, `non_numeric`, `physical_bound`, `negative_value`,
`outlier_flagged` (per column summary), `key_conflict`, `all_censored_column`,
`imputation_requested_not_applied`, `unknown_work_order_field`,
`unlogged_change`. `blocking=yes` means a rule or value needs confirmation
before publication.

### `contract_checklist.json`

`{"entries": [{"field", "expected_type", "mapped_to", "present", "actual_type",
"empty", "ok", "artifact", "note"}], "summary": {"total", "ok", "failed",
"empty", "unmapped", "failed_fields", "contract_type"}}`

### `audit_report.json`

Output of `audit.py`: `contract_checklist`, `unresolved_summary`,
`unresolved_items`, `recount` (`checks`, `ok`, `failed`), `summary`
(`ok`, `contract_ok`, `recount_ok`, ...), `errors`, `warnings`.

### `schema_before.json` / `schema_after.json`

Column name, detected type, unit, nullability and source for each table.

### `quality_report.md`

Sections: inventory, profile, issues/actions, duplicate groups, contract
checklist, unresolved items, recount checks, self-consistency checks, open
questions.

### `cleaning_plan.json`

Machine-readable rules: global policy, per-column actions, duplicate key,
censored policy and work-order merge state.

### `work_order_template.json`

Per-column confirmation template for a second pass. Save edits as
`/app/work/work_order.json`; `--stage finalize` merges it. `global` includes
`drop_key_conflicts` (default false) so a `key_conflict` is kept unless the
analyst explicitly authorises dropping it.

## Counts keys

`input_rows`, `output_rows`, `dropped_rows`, `tables`, `columns`,
`missing_cells`, `censored_cells`, `censored_substitutions`, `imputed_cells`,
`duplicate_groups`, `duplicate_extra_rows`, `key_conflicts`, `outlier_cells`,
`physical_bound_cells`, `unit_conversions`, `unit_incompatible`,
`unit_missing_cells`, `transform_records`, `date_normalized`, `date_ambiguous`,
`date_unparsed`, `text_normalized`, `numeric_format`, `unit_in_cell`,
`non_numeric_cells`, `before_after_rows`, `row_trace_rows`, `unlogged_changes`,
`unresolved_items`, `unresolved_blocking`, `cells_flagged`,
`agent_work_order_applied`, `contract_fields`, `contract_fields_ok`.

`audit.py` recomputes each count from the corresponding CSV and fails on any
mismatch.

## Status semantics

- `ok`: at least one table read, cleaned and validated; unresolved items are
  disclosed but not blocking.
- `partial`: a usable table was produced but a required input (dictionary, unit,
  work order) is missing, or some rows/columns remain unresolved.
- `empty`: no table or no data rows.
- `error`: the case file cannot be read or a fatal parse error occurred.

## No silent values

Any output number must be either observed, explicitly declared, or produced by
a documented conversion with its inputs in `transform_map.csv` /
`before_after.csv`. `validate.py` checks that every transform record has a
before/after row and that row counts reconcile; any changed cell without a
transform record becomes a blocking `unlogged_change` unresolved item.
