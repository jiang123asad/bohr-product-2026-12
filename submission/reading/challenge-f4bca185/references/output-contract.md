# Output contract

`result.json` is UTF-8 JSON. Records keep input order; dedupe flags point to the
earlier record.

## Required top-level fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | case id |
| `challenge_id` | string | `challenge-f4bca185` |
| `status` | `ok \| partial \| empty \| error` | outcome |
| `output_contract` | any | verbatim case contract or `null` |
| `summary` | string | rows, changes, duplicates, conflicts, review, imputation |
| `artifacts` | list | `{path, kind, sha256, bytes, note}` |
| `evidence` | list | quote/page/paragraph for source rows |
| `uncertainty` | list | unknown units, conflicts, extraction provenance |
| `missing` | list | missing tables/units/adjudication |
| `sources` | list | `{path, sha256, status, bytes, note}` |
| `change_records` | list | `{at, action, version}` |
| `validation` | object | validator report |
| `contract_compliance` | object | preserved/mapped/unmapped/null_keys |

## Cleaning fields

| Field | Type | Invariant |
|---|---|---|
| `tables` | list | table id/path/row count |
| `table_count` | int | equals `len(tables)` |
| `records` | list | one object per input row (never silently dropped) |
| `row_count` | int | equals `len(records)` |
| `schema` | object | fields, null counts, `imputed_count: 0` |
| `rules` | list | rule id/name/description |
| `cleaning_log` | list | rule/table/row/field/before/after/reason/source |
| `issues` | list | code/severity/table/row/detail |
| `needs_human` | list | row ids |
| `duplicates` | list | status/duplicate_of |
| `unit_conversions` | list | raw/canonical value/unit/factor/formula/status |
| `counts` | object | tables/rows/changes/duplicates/conflicts/unknown_units/needs_review/imputed |

## Record fields

| Field | Invariant |
|---|---|
| `table_id` | non-empty |
| `source_id` | non-empty |
| `row_id` | unique across output |
| `material`/`metric`/`condition` | normalized string or null |
| `value_raw`/`unit_raw` | original text preserved |
| `value` | canonical number; null for missing/range/censored |
| `unit` | canonical unit or raw unknown unit |
| `value_low`/`value_high` | range bounds (canonical) |
| `value_upper`/`value_lower` | censored bounds (canonical) |
| `uncertainty` | ± value or null |
| `page`/`paragraph_id`/`quote` | source locator or null |
| `flags` | list: missing_value, range_value, below_detection, above_detection, unknown_unit, duplicate_exact, duplicate_key, key_conflict, out_of_range, outlier_iqr, not_numeric |
| `needs_review` | boolean |
| `conversion_status` | unchanged/converted/range/below_detection/above_detection/unknown_unit |
| `conversion_factor`/`conversion_formula` | number/string or null |
| `duplicate_status`/`duplicate_of` | status/row id or null |
| `extra.*` | unmapped columns, preserved |

## Issue object

```json
{"code": "unknown_unit", "severity": "warning", "table_id": "extraction",
 "row_id": "extraction-R0007", "unit": "furlong",
 "detail": "no conversion applied; value is not comparable across units"}
```

Severity: `info`, `warning`, `error`. `warning`/`error` force `status: partial`.

## Schema

```json
{"fields": [{"name": "value", "type": "number", "unit": "canonical",
             "description": "converted numeric value; null for missing/range/censored"}],
 "null_counts": {"value": 2, "unit": 1},
 "row_count": 8, "table_count": 1, "imputed_count": 0}
```

`imputed_count` must be 0.

## Counts

```
tables, rows, changes, duplicates, conflicts, unknown_units, needs_review, imputed
```

`changes` = `len(cleaning_log)`; `duplicates` = `len(duplicates)`;
`conflicts` = records with `duplicate_status=key_conflict`;
`unknown_units` = records with `conversion_status=unknown_unit`;
`needs_review` = records with `needs_review=true`; `imputed` = 0.

## Contract aliases

`cleaned`/`rows`/`data` -> `records`; `schema`; `cleaning_log`/`change_log`;
`issues`; `duplicates`; `units`/`unit_conversions`.

Unknown keys become `null` and are listed in `contract_compliance.unmapped`.

## Validator invariants

1. Core fields, case id, status, contract echo, hashes.
2. Record row ids unique; table/source ids present; conversion status valid.
3. Missing flag => value null; range => low/high; censored => value null;
   converted => numeric + canonical unit; unknown unit => raw unit present.
4. Duplicate summary rows exist; status vocabulary valid.
5. Schema fields/type; row_count/table_count; `imputed_count=0`.
6. Counts match arrays.
7. Cleaning log entries have rule + row.
8. `status: ok` => no unknown units and no key conflicts.
9. No records => empty/partial/error.
10. Exit 1 on structural errors.
