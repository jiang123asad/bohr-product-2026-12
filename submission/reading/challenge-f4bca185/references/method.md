# Method: rules, units and deduplication

## 1. Table discovery

1. `case.tables` / `files` / `data` / `inputs` (paths or `{table_id, rows}`).
2. Otherwise all `.csv`, `.tsv`, `.json` under `/input`, excluding
   `case.json`, `task.md`, `corpus-manifest.json`, `material.json`,
   `primary-material.json`, `secondary-material.json`.

Table id: case id, file stem, or `table-N`. A table with zero rows produces
`empty_table` and no records.

## 2. Column mapping

Normalize header: strip BOM, lowercase, non-alphanumeric -> `_`, trim `_`.

Canonical fields and synonyms:

| Canonical | Synonyms |
|---|---|
| source_id | source, paper, paper_id, doi, document, document_id, study, study_id |
| row_id | row_id, record_id, extraction_id, id, uid |
| material | material, adsorbent, substance, compound, sample, sample_name, matrix, material_name |
| metric | metric, parameter, variable, endpoint, indicator, property, measure, measurement_type |
| condition | condition, treatment, experiment, group, setting, condition_name, test_condition |
| value | value, result, measurement, mean, data, value_raw, reported_value |
| unit | unit, units, uom, unit_raw, reported_unit |
| page | page, page_number, p, pdf_page |
| paragraph_id | paragraph_id, paragraph, para, para_id, block_id |
| quote | quote, evidence, sentence, text, source_text |
| notes | notes, note, comment, comments, remark |

`case.column_map` maps normalized headers to canonical fields and overrides
synonyms. Unmapped columns become `extra.<original>` and generate an
`unmapped_column` info issue. No silent drop.

`case.synonyms` can map material/metric values:

```json
{"material": {"activated carbon": ["activated charcoal"]}}
```

Only exact matches after whitespace/case normalization. A changed value is
logged as `S-001`/`S-002`.

## 3. Value parsing

| Pattern | Result |
|---|---|
| `12.5`, `+3`, `-0.2` | number |
| `1,23` | 1.23 (one comma, 1–2 decimals, <=3 leading digits) |
| `1,200` / `1,234.5` | thousands removed |
| `10-20`, `10 to 20`, `10~20` | `range`, low/high, value null |
| `<5`, `≤5`, `<=5` | `below_detection`, value null, upper=5 |
| `>5`, `≥5`, `>=5` | `above_detection`, value null, lower=5 |
| `12.3 ± 0.4`, `12.3 +/- 0.4` | value 12.3, uncertainty 0.4 |
| `12.3 (0.4)` | value 12.3, uncertainty 0.4 |
| `1.2 × 10^3`, `1.2 x 10^3`, `1.2e3` | 1200 |
| `NA`, `N/A`, `nan`, `null`, `-`, `—`, `nd`, `n.r.`, `not reported` | missing, value null |
| `approximately 12` | not_numeric; raw retained |

No midpoint for ranges. No substitution for censored values. No zero for
missing.

## 4. Unit conversion

`norm_unit` preserves case where it matters:

- `M` (molar) vs `m` (metre);
- `mM` (millimolar) vs `mm` (millimetre);
- `uM` vs `um`;
- `nM` vs `nm`.

Aliases: `µ/μ -> u`, `·/. -> /`, `l-1 -> /L`, `liter -> L`.

### Unit tables

| Dimension | Canonical | Factors |
|---|---|---|
| length | m | cm 0.01, mm 1e-3, um 1e-6, nm 1e-9, km 1e3 |
| mass | kg | g 1e-3, mg 1e-6, ug 1e-9, ng 1e-12 |
| time | s | ms 1e-3, min 60, h 3600, day 86400 |
| volume | L | mL 1e-3, uL 1e-6 |
| mass concentration | mg/L | g/L 1000, ug/mL 1, ng/mL 1e-3, mg/mL 1000, ug/L 1e-3 |
| molar | mol/L | M 1, mM 1e-3, uM 1e-6, nM 1e-9 |
| specific area | m2/g | m²/g 1 |
| pressure | Pa | kPa 1e3, MPa 1e6, bar 1e5, atm 101325 |
| energy | J | kJ 1e3, cal 4.184 |
| frequency | Hz | kHz 1e3, MHz 1e6 |
| percent | % | percent 1 |
| temperature | °C/K | no offset conversion in v1 |

`m/mm/um/nm` are ambiguous with molar units. They are treated as length unless
the metric text matches `molar|concentration|MIC|IC50|Km|dissociation|mol`.
The output keeps raw and canonical units, so a reviewer can see the decision.

Every conversion writes:

```
value_raw, unit_raw -> value, unit
factor, formula
conversion_status: unchanged|converted|range|below_detection|above_detection|unknown_unit
```

Unknown unit: no factor, no conversion, `needs_review=true`. The numeric value is
retained but is not comparable across units.

## 5. Row identity

`row_id` = supplied `row_id`/`record_id`/`id`, or `<table>-R0001` in input order.
A duplicate row keeps its own id and points to the earlier row via `duplicate_of`.

## 6. Deduplication

Key: `source_id`, `material`, `metric`, `condition` (configurable
`key_columns`).

| Status | Test | Action |
|---|---|---|
| `duplicate_exact` | same key + same raw value/unit/page/paragraph | flag, keep row |
| `duplicate_key` | same key + same canonical value/unit | flag, keep row |
| `key_conflict` | same key + different canonical value/unit | flag, no merge, review |
| separate | different source or condition | never merged |

There is no automatic deletion and no automatic winner. Same values from two
different sources are two experiments, not duplicates. Same source with different
conditions are two conditions, not duplicates.

## 7. Outliers

1. `valid_ranges` (case) per metric, values in canonical units. Outside ->
   `out_of_range`, `needs_review`; value unchanged.
2. IQR per (metric, unit) when >= 4 numeric values: below Q1-1.5IQR or above
   Q3+1.5IQR -> `outlier_iqr`; value unchanged.

Outlier flags are not deletions and not proof of error.

## 8. Schema and audit

`schema.json`:

```json
{"fields": [{"name": "value", "type": "number", "unit": "canonical", "description": "..."}],
 "null_counts": {"value": 2, ...}, "row_count": 8, "table_count": 1,
 "imputed_count": 0}
```

`cleaning-log.csv` rows: `rule, table_id, row_id, field, before, after, reason,
source`. Rule ids: `S-001` material synonym, `S-002` metric synonym, `U-001`
unit conversion, `U-002` unknown unit (issue, not log), `M-001` missing, `M-002`
range, `M-003` censored, `D-001` exact duplicate, `D-002` key conflict, `O-001`
valid range, `O-002` IQR.

## 9. Status

| Condition | Status |
|---|---|
| no table | `empty` |
| table but zero rows | `partial` |
| unknown unit / key conflict / warning / error | `partial` |
| clean rows, info flags only | `ok` |

`imputed_count` is always 0, including `ok`.

## 10. Boundary cases

- **Wide table** (one column per metric): not melted; only `value`/`unit` long
  format is supported. Documented limit.
- **Unit inside value** (`12 mg/L`): split when the value part parses as a
  number/range/censored value; otherwise raw retained.
- **Unit mismatch across metric**: conversion still applies by unit dimension,
  but comparability is the reviewer's responsibility; the output does not force
  a metric's unit.
- **Different source/conditions**: never conflated, even if values match.
- **Conflicting values after conversion**: key conflict; no adjudication.
- **Missing unit but numeric value**: `unit=null`; no assumed unit.
- **Temperature °C vs K**: recorded but not offset-converted; declared limit.
