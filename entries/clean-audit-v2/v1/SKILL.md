---
name: data-cleaning-audit
description: Clean a supplied experimental table without silent imputation. Profiles columns, applies an explicit data dictionary, parses header units, distinguishes empty/declared/sentinel/censored values, flags duplicate and conflicting rows, checks physical bounds and reversible unit conversions, and emits cleaned data plus a row-level cleaning log and quality report. Use when a task provides raw CSV/XLSX/SQLite measurements, a dictionary or work order, and asks for cleaning, harmonisation, QC, missing-value handling, duplicate resolution, unit conversion, schema reconciliation, or an auditable cleaned dataset.
---

# Data cleaning with an audit trail

This Skill turns a raw experimental table into a cleaned table plus a record of
every decision. It is deliberately conservative: it never fills a missing value
with a mean, a model prediction, or a "reasonable" number. A cell is either
observed, explicitly declared missing, a sentinel, censored, or left unresolved
and reported.

## When to use

Use when the input contains:

- one or more tabular files (`.csv`, `.xlsx`, `.xls`, `.sqlite`, `.db`, `.json`),
- a data dictionary, codebook, work order, or column-level QC rules
  (optional but strongly preferred), and
- a request to clean, harmonise, QC, deduplicate, convert units, reconcile a
  schema, or prepare an analysis-ready table.

Typical triggers: `clean this dataset`, `data cleaning`, `QC`, `harmonise units`,
`missing values`, `deduplicate`, `schema mapping`, `cleaning log`, `数据清洗`,
`缺失值`, `单位换算`, `去重`, `数据字典`.

Do not use for: statistical testing, visualisation, causal inference, or
inventing values that were not measured. Those are separate Skills.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | case id, table paths, optional dictionary, rules, work order, output contract |
| `/input/task.md` | no | task-specific cleaning instructions |
| supplied data files | yes | CSV/XLSX/SQLite/JSON tables |

The script adapts to common keys (`data_files`, `tables`, `files`,
`dataset`, `dictionary`, `data_dictionary`, `codebook`, `work_order`,
`cleaning_rules`, `rules`) and common table containers. It reads actual files;
it does not infer data from a label.

## Outputs

| File | Purpose |
|---|---|
| `cleaned.csv` / `cleaned__<table>.csv` | cleaned table(s), one row per input row retained |
| `profile.json` | column profile before cleaning: types, missingness, units, ranges, duplicates |
| `schema_before.json` / `schema_after.json` | column names, types, units, rename history |
| `cleaning_log.csv` | one row per cell/row action: row id, column, before, after, action, rule, reason |
| `transform_map.csv` | reversible map for every value changed by unit conversion or coding |
| `censored_values.csv` | `<LOD`, `>ULOQ`, and similar censored values with bound and unit |
| `duplicates.csv` | exact, key-level and near-duplicate groups with the kept row |
| `dropped_rows.csv` | rows removed and the explicit rule that removed them |
| `quality_report.md` | human-readable profile, decisions, unresolved issues and limits |
| `cleaning_plan.json` | machine-readable rules actually applied; editable template for a second pass |
| `work_order_template.json` | per-column work order for an agent or analyst |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty, sources |

## Workflow

The evaluator installs this package as `/skills/weekly-skill`.

### 1. Prepare a conservative baseline

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --stage prepare
```

This reads the real tables, applies the dictionary/rules that are present, and
writes a complete baseline. Ambiguous columns are left unchanged and listed in
`quality_report.md` and `cleaning_plan.json`. The output directory and input
case file are excluded from table discovery, so repeated runs stay idempotent.

### 2. Review the profile and work order

Read:

- `profile.json` — types, missingness, units, ranges, duplicate counts;
- `quality_report.md` — unresolved issues and the exact rule applied;
- `work_order_template.json` — one row per column, with the decisions that need
  confirmation.

Do not "fix" a column just because it looks odd. Decide from the dictionary,
SOP, instrument range, or the task text, and record the source.

### 3. Write explicit overrides

Save `/app/work/work_order.json` (the baseline template is
`work_order_template.json`):

```json
{
  "global": {"censored_policy": "keep_blank", "dedup_key": ["sample_id", "timepoint"]},
  "columns": {
    "nitrate_mg_L": {"target_unit": "mg/L", "target_type": "numeric", "physical_min": 0, "physical_max": 100},
    "sample_id": {"target_type": "string"}
  },
  "drop_rows": [{"row": 7, "reason": "duplicate of row 3"}],
  "rename": {"nitrate_mg_L": "nitrate"}
}
```

Only fields understood by `merge_work_order` are applied. Unknown fields are
reported, not guessed.

### 4. Finalise

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --stage finalize \
  --work /app/work
```

The final pass re-reads the raw files, applies the merged rules, rewrites every
artifact, and records `change_records`.

### 5. Validate independently

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` re-reads the raw data and checks row conservation, duplicate
handling, unit arithmetic, log coverage, schema/contract preservation and the
absence of silent imputation.

## Method and rubric

1. **Profile before changing.** For every column record detected type, missing
   count, unique count, numeric range, unit candidates and duplicate keys.
2. **Dictionary first.** Match columns to dictionary entries by normalized name
   and synonyms. A dictionary type (`number`, `date`, `text`) sets the target
   type; otherwise the inferred type from the values is used. The inferred type
   is always kept in the profile. A dictionary unit overrides a header unit only
   when the dictionary is explicitly marked authoritative; record the conflict.
3. **Header units are parsed, not stripped.** `nitrate_mg_L` becomes
   `nitrate` + `mg/L`; `temperature_C` becomes `temperature` + `°C`. A numeric
   suffix that is not a known unit is not removed.
4. **Missing-value taxonomy.** Distinguish:
   - `empty` — blank;
   - `declared` — `NA`, `ND`, `null`, `-`, or a dictionary missing code;
   - `sentinel` — `-999`, `-9999`, etc.;
   - `censored_lower` — `<LOD`, `<0.01`;
   - `censored_upper` — `>ULOQ`;
   - `non_numeric` — text in a numeric column.
   Never replace any of these with 0, mean, median, or a model prediction.
5. **Zero is data.** A true numeric `0` is preserved and noted; it is not a
   missing value.
6. **Censored values are kept as censored.** `value` stays null and `bound`,
   `unit`, `censoring` are recorded. Optional `lod_over_2` is applied only when
   the task or dictionary explicitly asks for it; the transform map records it.
7. **Duplicates are classified, not blindly dropped.**
   - exact duplicates: identical across all non-key columns;
   - key duplicates: same key, different values;
   - key conflicts: same key, contradictory values in a required column;
   - near duplicates: normalized-string distance within a stated threshold.
   The kept row and the reason are written to `duplicates.csv`; dropped rows
   go to `dropped_rows.csv`.
8. **Physical bounds and robust checks.** Bounds come from the dictionary, the
   work order, or an explicit task rule. Robust z / IQR flags are **flags**, not
   deletion rules. A value outside a stated physical bound is logged and, only
   if the rule says so, set to missing.
9. **Units are converted reversibly.** Supported families include mass,
   concentration (including `mg/L == µg/mL`), temperature (affine), time and
   length. The source unit is the parsed cell unit, else the header/dictionary
   unit; a work-order target unit does not relabel the source. The original
   value, original unit, factor/offset and resulting value are written to
   `transform_map.csv`. Whitespace trimming, numeric-format normalisation and
   in-cell unit stripping are recorded there as well as in `cleaning_log.csv`.
10. **Schema reconciliation.** Renames, splits and merges are recorded in
    `schema_before.json` and `schema_after.json`; no column silently disappears.
11. **Row conservation.** Every input row is accounted for in `cleaned.csv`,
    `dropped_rows.csv`, or both (with a duplicate link). `validate.py` checks
    this arithmetic.

### Quality bar

- A second person can reproduce every changed cell from `cleaning_log.csv`
  plus `transform_map.csv`.
- No missing value is filled unless an explicit rule says so, and then the rule
  and its source are recorded.
- Every dropped row has a rule and a reason.
- Units in the cleaned table are explicit; no mixed-unit column remains.
- The output contract is preserved verbatim and aliased at the top level.

## Failure handling

| Situation | Action |
|---|---|
| No table found | `status: empty`; write `profile.json` with the searched paths; do not fabricate data |
| Unreadable file | `status: error` or `partial`; list the file and exception; other tables still processed |
| Dictionary missing | Proceed with header-based profiling; mark every inferred type/unit `to_confirm` |
| Dictionary/header conflict | Keep the raw value; record both units and the conflict; do not convert until resolved |
| Ambiguous numeric column | Leave as text, flag `non_numeric`; do not coerce |
| Unsupported unit | No conversion; record `unit_unsupported` and the original value |
| Duplicate key with conflicting required values | Keep both until a rule resolves; mark `key_conflict` |
| All values censored | Keep the column, report `all_censored`; do not impute |
| Empty result after filters | Return `status: partial` with the filter rule; do not pad rows |

## Limits

- The Skill does not decide which scientific unit is correct when the source is
  ambiguous; it records the ambiguity.
- Robust outlier flags are not proof of error.
- Near-duplicate matching is conservative and threshold-based; it can miss
  semantic duplicates.
- The Skill does not perform statistical analysis or imputation modelling.
- A cleaning decision can be scientifically wrong even when it is perfectly
  logged; the log makes it reviewable, not automatically correct.

## Minimal synthetic example

`examples/mini_case.json` + `examples/mini_data.csv` contain 13 synthetic rows
with a duplicate, a key conflict, a censored value, a `-999` sentinel and a
unit conversion. Run:

```bash
python scripts/run.py --input examples/mini_case.json --out /tmp/clean_out
python scripts/validate.py --input examples/mini_case.json --result /tmp/clean_out/result.json --out /tmp/clean_out
```

Expected (engineering test only, not a scientific result): 13 input rows,
3 duplicate groups, 1 key conflict, 2 censored values, 1 unit conversion,
0 imputed values, 3 duplicate rows dropped at finalisation, 10 retained rows.
See `examples/expected.md`.
