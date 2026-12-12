# Failure modes

## No table / empty table

| Situation | Action |
|---|---|
| No CSV/TSV/JSON and no `case.tables` | `empty`; no fabricated rows |
| Table exists but has no data rows | `partial`; `empty_table` issue |
| JSON shape not a list/rows | `table_read_error`; table skipped |
| Encoding damaged | replacement characters retained; issue; no invented text |
| Wide-format table (one column per metric) | not melted; use long format; documented limit |

## Missing values

| Input | Action |
|---|---|
| `NA`, `N/A`, `null`, `-`, `—`, `nd`, `n.r.`, `not reported` | `value=null`, `missing_value` flag |
| Empty cell | same |
| `approximately 12` | `not_numeric`, raw retained |
| Missing unit | `unit=null`; no assumed unit |
| Missing source id | falls back to table id; issue is possible |

No zero, mean, median, forward-fill, or model imputation. `imputed_count=0`.

## Ranges / censored values

| Input | Action |
|---|---|
| `10-20` | `value_low=10`, `value_high=20`, `value=null` |
| `<5` | `value_upper=5`, `value=null`, below_detection |
| `>5` | `value_lower=5`, `value=null`, above_detection |
| `12 ± 0.4` | value 12, uncertainty 0.4 |
| Range with unknown unit | bounds retained; unknown unit flagged |

No midpoint. No substitution with the detection limit. No `0` for below
detection.

## Unit problems

| Situation | Action |
|---|---|
| Unknown unit (`furlong`) | no conversion; raw retained; `unknown_unit`; review |
| Ambiguous `m`/`mm`/`um`/`nm` | length unless metric indicates molar context; documented |
| `M` vs `m` | case-sensitive; molar vs metre |
| `mM` vs `mm` | case-sensitive; millimolar vs millimetre |
| `µg/mL` vs `ug/mL` | normalized to same |
| `mg L-1` | normalized to `mg/L` |
| Unit only in value | split when the numeric part parses |
| No unit | value retained; unit null; not comparable |
| Temperature °C/K | recorded; no offset conversion in v1 |

## Duplicates and conflicts

| Situation | Status | Action |
|---|---|---|
| Same row repeated exactly | `duplicate_exact` | flag, keep row, `duplicate_of` |
| Same key, same canonical value | `duplicate_key` | flag, keep row |
| Same key, different value | `key_conflict` | flag, no merge, human review |
| Same material different spelling | synonym map -> normalized; log |
| Different source | never duplicate; separate experiment |
| Different condition | never merged; separate condition |
| Same value in two papers | not merged; two sources |

A literal conversion cannot adjudicate a scientific conflict. The Skill reports
the conflict; a human decides.

## Outliers

| Situation | Action |
|---|---|
| Outside `valid_ranges` | `out_of_range`; value unchanged; review |
| Outside 1.5 IQR (>=4 values) | `outlier_iqr`; value unchanged |
| Single value | no IQR flag |
| Suspected typo | not corrected automatically; conflict/review |

Outlier flags do not delete rows.

## Contract / validation

| Situation | Action |
|---|---|
| Contract asks for deleted duplicates | not deleted; flagged rows retained; unknown key null |
| Contract asks for imputed values | refused; `imputed_count=0` |
| Validator finds duplicate row ids | fix row id generation; do not drop rows |
| Validator finds missing=>value | fix parser; do not fill value |
| Validator finds unknown unit in `ok` | downgrade to partial |
| Validator finds count mismatch | regenerate; never hand-edit result.json |

## Scientific honesty

- Extraction records are not the original experimental data.
- Different sources/conditions are not conflated.
- Conversion is arithmetic, not adjudication.
- Unknown units remain unknown.
- Missing remains missing.
