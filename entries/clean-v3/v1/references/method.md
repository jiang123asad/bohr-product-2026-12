# Method — data cleaning and audit

## 1. Input normalization

For each table, the reader records the source path, sheet/table name, encoding,
delimiter and header row. Columns are normalized only for matching; the display
name and original name are both stored.

`split_header_unit` recognizes a known unit suffix at the end of a header
(`_mg_L`, ` (µg/mL)`, `_C`, `_h`) by trying the longest suffix first. A suffix
that is not a known unit is not removed.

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
- **key**: all key columns equal;
- **key_conflict**: key equal but a required value contradicts;
- **near**: normalized text distance below a stated threshold.

The first occurrence is kept by default; the kept row id and reason are written
for every group. `validate.py` checks row conservation and that no key conflict
was silently dropped.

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
never applied when either unit is unknown or belongs to a different family.

## 5. Bounds and outliers

Physical bounds come from the dictionary, work order or task rule. A value
outside a bound is logged as `physical_bound`; it is set missing only when the
rule says `drop`/`set_missing`.

Robust checks use median/MAD (modified z) and the IQR rule. They produce flags,
never deletions. A flag is evidence for review, not proof of error.

## 6. Row accounting

```
input_rows = retained_rows + dropped_rows
retained_rows = cleaned_rows + duplicate_rows_kept_with_link
```

`validate.py` recomputes these counts from the raw files and compares them with
the artifacts. A mismatch is an error, not a warning.

## 7. Determinism

- No random seed is used.
- Duplicate groups are ordered by first occurrence and then by stable row id.
- Column order follows the input, with renames applied in place.
- Re-running the same input and work order produces identical CSV content.

## 8. What is not done

No mean/median/model imputation, no outlier deletion by default, no unit
guessing, no schema invention, and no claim that a cleaned value is scientifically
correct when the source is ambiguous.
