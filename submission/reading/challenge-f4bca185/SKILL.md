---
name: literature-data-cleaner
description: >-
  Clean and standardize literature-extracted tables while preserving raw values,
  source locators and a row-level change log. Maps columns, converts units with
  explicit factors/formulas, marks missing/range/censored/unknown-unit values,
  detects duplicate extractions and key conflicts without merging unlike
  conditions, and exports a human-review list. Use for 文献数据清洗, 单位标准化,
  字段映射, 重复记录, 缺失值, 异常报告, data cleaning.
---

# Literature data cleaner

Turns a messy extraction table into a typed, unit-standardized table with a
rule-numbered change log. It never imputes a missing value, never silently
converts an unknown unit, and never merges different experiments/materials/
conditions into one row.

## When to use

- A case supplies literature extraction records (CSV/TSV/JSON) with inconsistent
  column names, units, missing codes, ranges, duplicates or outliers.
- You need a cleaned table plus a per-row audit trail and human-review list.
- You need exact unit conversion formulas and preserved raw values.
- You need to distinguish duplicate extraction from duplicate experiment.

Do not use for: the original experimental dataset, scientific adjudication of
conflicting measurements, fuzzy entity resolution across papers, or imputation.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | usually | case id, `tables`, `column_map`, `synonyms`, `valid_ranges`, `output_contract` |
| `/input/*.csv`, `*.tsv`, `*.json` | yes | extraction records |
| `/input/task.md` | optional | cleaning scope |

Case fields:

```json
{"tables": ["extraction.csv"],
 "column_map": {"source": "source_id", "compound": "material"},
 "synonyms": {"material": {"activated carbon": ["activated charcoal"]}},
 "valid_ranges": {"removal efficiency": [0, 100]},
 "key_columns": ["source_id", "material", "metric", "condition"]}
```

`tables` may be paths or inline `{table_id, rows}`. Without it, all CSV/TSV/JSON
under `/input` are used, excluding case/manifest/material files.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | records, schema, rules, cleaning log, issues, duplicates, counts |
| `cleaned.csv` | typed table with raw + canonical values, flags, review flag |
| `cleaned.json` | records + schema + rules |
| `schema.json` | field dictionary, null counts, `imputed_count: 0` |
| `cleaning-log.csv` | rule id, row, field, before, after, reason, source |
| `issues.json` | issues + `needs_human` row ids |
| `unit-conversions.csv` | raw/canonical value, unit, factor, formula, status |
| `duplicates.json` | duplicate_exact / duplicate_key / key_conflict |
| `report.md` | readable report |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill

python "$SKILL_DIR/scripts/run.py" --input /input --task /input/task.md \
  --out /app/output --work /app/work

python "$SKILL_DIR/scripts/validate.py" --input /input \
  --result /app/output/result.json --report /app/output/validation.json
```

One deterministic run. Re-running on the same input yields the same row ids and
flags.

## Method

### 1. Column mapping

Header normalization: UTF-8 BOM stripped, lowercase, non-alphanumerics -> `_`.
Canonical fields: `source_id`, `row_id`, `material`, `metric`, `condition`,
`value`, `unit`, `page`, `paragraph_id`, `quote`, `notes`.

Synonyms include source/paper/doi, material/compound/adsorbent,
metric/parameter/endpoint, value/result/measurement, unit/uom, condition/treatment,
page/page_number, paragraph/para, quote/evidence, notes/comment.

`case.column_map` overrides synonyms. Unmapped columns are preserved as
`extra.<name>` and listed in `unmapped_column` issues; no column is silently
dropped.

### 2. Value parsing

| Input | Parsed |
|---|---|
| `12.5` | number 12.5 |
| `1,23` | 1.23 (decimal comma) |
| `1,200` | 1200 (thousands) |
| `10-20` / `10 to 20` | range low=10, high=20; `value=null` |
| `<5` / `≤5` | below detection; `value=null`, `value_upper=5` |
| `>5` | above detection; `value=null`, `value_lower=5` |
| `12.3 ± 0.4` | value 12.3, uncertainty 0.4 |
| `12.3 (0.4)` | value 12.3, uncertainty 0.4 |
| `1.2 x 10^3` / `1.2e3` | 1200 |
| `NA`, `N/A`, `-`, `—`, `nd`, `n.r.`, `not reported` | missing; `value=null` |
| prose / unit-only | `not_numeric`; raw retained |

No midpoint for a range; no substitution for a censored value; no zero for a
missing value.

### 3. Unit conversion

Units are case-sensitive where it matters (`M` molar vs `m` metre, `mM` vs
`mm`). Supported dimensions:

| Dimension | Canonical | Examples |
|---|---|---|
| length | m | cm, mm, µm, nm, km |
| mass | kg | g, mg, µg, ng |
| time | s | ms, min, h, day |
| volume | L | mL, µL |
| mass concentration | mg/L | g/L, µg/mL, ng/mL, mg/mL |
| molar | mol/L | M, mM, µM, nM |
| specific area | m2/g | m²/g |
| pressure | Pa | kPa, MPa, bar, atm |
| energy | J | kJ, cal |
| frequency | Hz | kHz, MHz |
| percent | % | percent |
| temperature | °C/K | °C, K (no offset conversion in v1) |

`m/mm/um/nm` are treated as length unless the metric text indicates molar
context (molar, concentration, MIC, IC50, Km, dissociation, mol). This ambiguity
is documented; an explicit `uM`/`mM` should be used when available.

The record keeps:

- `value_raw`, `unit_raw` — verbatim;
- `value`, `unit` — canonical;
- `conversion_factor`, `conversion_formula`, `conversion_status`.

`unknown_unit`: no conversion, raw value/unit retained, `needs_review=true`, and
an issue. `conversion_status` values: `unchanged`, `converted`, `range`,
`below_detection`, `above_detection`, `unknown_unit`.

Temperature: v1 records °C/K but does not apply the 273.15 offset; a metric
mixing °C and K will not be silently combined. This is a declared limit.

### 4. Deduplication

Row identity: `source_id` + supplied `row_id`; generated `table-R0001` otherwise.

| Status | Test | Action |
|---|---|---|
| `duplicate_exact` | same source/material/metric/condition/raw value/unit/page/paragraph | flag; row kept; `duplicate_of` |
| `duplicate_key` | same key, same canonical value/unit | flag; row kept; `duplicate_of` |
| `key_conflict` | same key, different value/unit | flag; **not merged**; human review |
| separate experiments | different source or condition | never merged |

"No merge" is the default. A literal unit conversion is not a scientific
adjudication; two rows that disagree after conversion remain a conflict.

### 5. Outliers

- `valid_ranges` per metric (canonical unit): outside -> `out_of_range` flag,
  value unchanged, `needs_review`.
- IQR: >= 4 values per metric+unit; outside 1.5 IQR -> `outlier_iqr` flag, value
  unchanged. No deletion.

### 6. Schema and audit

`schema.json` lists fields/types/units, null counts, row/table counts and
`imputed_count: 0`. `cleaning-log.csv` records every normalization/conversion
with a rule id (`S-001`, `S-002`, `U-001`, ...), before/after, reason and source.
`issues.json` lists missing/range/unknown/duplicate/conflict/outlier/unmapped
issues with severity.

## Status

| Condition | Status |
|---|---|
| no tables | `empty` |
| tables but no rows | `partial` |
| any unknown unit or key conflict or warning/error | `partial` |
| rows cleaned, only info flags | `ok` |

A `partial` result is still a complete cleaned table; it signals unresolved
human decisions. `imputed_count` is always 0.

## Contract handling

`output_contract` preserved verbatim. Aliases: `cleaned`/`rows`/`data` ->
`records`; `schema`; `cleaning_log`/`change_log`; `issues`; `duplicates`;
`units`/`unit_conversions`. Unknown keys `null` + `contract_compliance.unmapped`.

## Failure handling

| Situation | Action |
|---|---|
| No tables | `empty`; no fabricated rows |
| Empty table | `partial`; `empty_table` issue |
| Encoding error | replacement chars; issue; no invented text |
| Unknown unit | no conversion; `unknown_unit`; review |
| Missing code | null; no imputation |
| Range/censored | low/high or bound; no midpoint/substitution |
| Decimal ambiguity | explicit comma rule; raw kept |
| Duplicate exact | flag, keep row |
| Key conflict | flag, no merge, human review |
| Outlier | flag, no deletion |
| Unmapped column | preserve `extra.*`; issue |
| Different conditions/sources | never conflated |

## Limits

- Only exact synonym maps; no fuzzy matching or ontology alignment.
- Unit table is finite; unknown units are not guessed.
- Temperature offset not applied in v1.
- IQR/range outliers are flags, not errors.
- No scientific adjudication of conflicting values.
- Extraction records are not the original experimental data.
- No imputation, no synthetic rows, no silent row deletion.
- Wide-format tables (one column per metric) are not melted; use long format or
  a `value`/`unit` mapping.

## Minimal example

`examples/mini_case.json` + `examples/mini_extraction.csv` are labelled
**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER**. Eight rows include a synonym,
`NA`, `<5`, `500 µg/mL`, `0.5 g/L`, an unknown unit (`furlong`), a key conflict
(60 vs 55), and an exact duplicate.

Expected: 8 rows, `500 µg/mL` and `0.5 g/L` both -> `500 mg/L`, missing null,
`<5` as upper bound 5, unknown unit retained with review, exact duplicate and
key conflict flagged, `imputed_count=0`, `status: partial`. See
`examples/expected.md`.

```bash
python "$SKILL_DIR/scripts/run.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --out /tmp/mini_clean --work /tmp/mini_clean_work
python "$SKILL_DIR/scripts/validate.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --result /tmp/mini_clean/result.json
```

## Files

```
SKILL.md
scripts/run.py                 mapping, parsing, conversion, dedupe, outliers, artifacts
scripts/validate.py            schema/log/duplicate/imputation checks
scripts/selftest.py            messy CSV + empty test
scripts/reading_common.py      shared IO/validation helpers
references/method.md           detailed rules and unit table
references/output-contract.md  schema and invariants
references/failure-modes.md    missing/unknown/conflict handling
examples/mini_case.json        synthetic case
examples/mini_extraction.csv   synthetic messy table
examples/expected.md           expected synthetic output
```

Version 1.0.0. Python 3.10+; standard library only (CSV/JSON).
