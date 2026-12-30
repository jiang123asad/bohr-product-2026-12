# Method — data cleaning and audit

## 1. Input normalization

For each table, the reader records the source path, sheet/table name, encoding,
delimiter and header row. Reads are UTF-8 (with BOM), then GB18030/CP1252/Latin-1
fallbacks, with mojibake repair recorded as `encoding_repair`. The output
directory is excluded from file discovery so repeated runs do not ingest their
own artifacts.

Columns are normalized only for matching; the display name and original name
are both stored. `split_header_unit` recognizes a known unit suffix at the end
of a header (`_mg_L`, ` (µg/mL)`, `_C`, `_h`) by trying the longest suffix
first. A suffix that is not a known unit is not removed.

A dictionary type (`number`/`date`/`text` and common aliases) sets the target
type; otherwise the inferred type from the values is used. The inferred type is
always kept in the profile so a dictionary override remains visible.

## 2. Missing-value taxonomy

| Kind | Example | Value stored | Counted as observed? |
|---|---|---|---|
| empty | `` | null | no |
| declared | `NA`, `ND`, `-` | null | no |
| sentinel | `-999`, `-9999` | null + sentinel note | no |
| censored lower | `<LOD`, `<0.01` | null + bound | no (but retained) |
| censored upper | `>ULOQ` | null + bound | no (but retained) |
| non-numeric | `abc` in a numeric column | null + raw text | no |
| true zero | `0` | 0 | yes |

The optional `lod_over_2` policy sets a censored value to `bound/2`; it is only
used when explicitly requested and is recorded in `transform_map.csv`.

## 3. Duplicate classes

- **exact**: all non-key, non-audit columns equal;
- **near_key**: key equal after case/space/punctuation normalization but raw key
  spelling differs, and all other columns are equal;
- **key_duplicate**: key columns equal and all other columns equal;
- **key_conflict**: key equal but a required value contradicts.

The first occurrence is kept by default; the kept row id and reason are written
for every group. When `duplicate_action=drop`, exact, near_key and key_duplicate
extra rows are dropped with a reason in `dropped_rows.csv`. A `key_conflict`
group is **kept in full even when `duplicate_action=drop`**, unless the work
order explicitly sets `drop_key_conflicts=true`; the group remains a blocking
item in `unresolved_items.csv`. `validate.py` checks row conservation and that
every dropped row has a reason.

## 4. Unit conversion

Supported families:

- mass: `g`, `mg`, `µg`, `ng`;
- concentration: `g/L`, `mg/L`, `µg/mL`, `ng/mL` (mass-concentration
  equivalence is handled explicitly);
- temperature: affine `°C ↔ K ↔ °F`;
- time: `s`, `min`, `h`, `day`;
- length: `m`, `cm`, `mm`, `µm`.

For a linear unit conversion the map stores `value_out = value_in * factor +
offset`; for temperature the affine offset is stored separately. A conversion is
never applied when either unit is unknown or belongs to another family; such a
cell is set blank and listed as blocking in `unresolved_items.csv`. A unit
written inside a cell (`12 µg/L`) with the same target unit is stripped and
logged as `unit_in_cell` (R-UNIT-04), keeping the raw string in
`before_after.csv` / `transform_map.csv`. Scaled results are tidied to 14
significant digits to remove binary float noise while preserving the recorded
factor and raw value.

## 5. Bounds and outliers

Physical bounds come from the dictionary, work order or task rule. A value
outside a bound is logged as `physical_bound`; it is set missing only when the
rule says `drop`/`set_missing` (this engine only flags). Robust checks use
median/MAD (modified z) and the IQR rule; their flags are summarized per column
in `unresolved_items.csv` and never delete values. A flag is evidence for
review, not proof of error.

## 6. Date and text normalization

- Dates are parsed against an explicit format list; ISO-like formats win,
  day-first vs month-first pairs are marked `DATE_AMBIGUOUS` (a non-blocking
  review item), unparseable strings are kept raw and marked `DATE_UNPARSED`
  (blocking). Normalized dates are logged as `date_normalized` (R-DATE-01).
- Leading/trailing whitespace is trimmed and logged as `text_trimmed`
  (R-FMT-01); mojibake repair is `encoding_repair` (R-FMT-02); scientific
  notation or thousands separators are parsed and logged as
  `numeric_format_normalized` (R-FMT-03). Ordinary decimal spellings with the
  same numeric value are not logged because the value is unchanged.
- Any raw-to-clean difference that has no transform record is detected during
  trace building as `unlogged_change` and becomes a blocking unresolved item.

## 7. Row-level traceability

`before_after.csv` has one row per input row and output column (or only changed
cells when the table exceeds 300,000 cells, recorded as
`before_after_mode=changed_only`): `record_id`, `table`, `source_row`, output
`column`, `source_column`, `raw_value`, `clean_value`, `changed`, `kind`,
`rule`, `qc_flags`, `row_status` (kept/dropped). Dropped rows remain in this
file with their raw and cleaned values.

`row_trace.csv` has one row per input row: `record_id`, `source_row`,
`row_status`, `drop_reason`, `qc_flags`, changed cell count/columns/rules, and
SHA-256 of the raw row and the cleaned row.

`transform_map.csv` keeps the reversible record for each changed cell (raw,
clean, kind, rule, inverse, from/to unit). `before_after.csv` must cover every
transform record; `validate.py` checks this.

## 8. Counts, contract checklist and unresolved items

- `cleaning_log.csv` groups issue codes by table/column with row counts, action,
  rule, sample row ids and reversible flag.
- `audit.py` recomputes every count from the CSV artifacts (`recount`) and
  checks each `output_contract` key for presence and expected type
  (`contract_checklist.json`, `audit_report.json`). Any mismatch fails audit.
- `unresolved_items.csv` lists unprocessed/uncertain items separately with
  `kind`, `table`, `column`, `record_id`, `detail`, `current_state`,
  `needed_confirmation`, `blocking` and `rule`. Unknown work-order fields and
  unauthorised imputation requests are included, never silently applied.
- `quality_report.md` prints the profile, actions, duplicate groups, contract
  checklist, unresolved items, recount table and open questions.

## 9. Row accounting

```
input_rows = retained_rows + dropped_rows
retained_rows = cleaned_rows
row_trace_rows = input_rows
```

`validate.py` recomputes these counts from the raw files and compares them with
the artifacts. A mismatch is an error, not a warning.

## 10. Determinism

- No random seed is used.
- Duplicate groups are ordered by first occurrence and then by stable row id.
- Column order follows the input, with renames applied in place.
- Re-running the same input and work order produces identical CSV content.

## 11. What is not done

No mean/median/model imputation, no outlier deletion by default, no unit
guessing, no schema invention, and no claim that a cleaned value is scientifically
correct when the source is ambiguous.
