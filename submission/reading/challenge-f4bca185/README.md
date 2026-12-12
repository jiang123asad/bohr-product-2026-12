# Literature data cleaner

Clean literature-extracted tables with raw values, source locators, explicit
unit formulas, duplicate/conflict flags and a row-level change log. Missing
values are never imputed; unlike conditions/sources are never merged.

Submission for `challenge-f4bca185` (Bohr Product 2026-12, data cleaning).

## Quick start

```bash
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
```

Requirements: Python 3.10+; standard library only (CSV/JSON).

## What it does

1. Loads CSV/TSV/JSON extraction tables (or inline rows).
2. Maps column synonyms to canonical fields; preserves unmapped columns as
   `extra.*`.
3. Parses numbers, decimal commas, thousands, ranges, `<x`/`>x`, `±`, scientific
   notation, and missing codes.
4. Converts units with a dimension table and records `factor`, `formula`,
   `status`; unknown units are left unconverted and flagged.
5. Flags `out_of_range` (configured) and `outlier_iqr` without changing values.
6. Detects exact duplicates, duplicate keys and key conflicts; never merges
   different conditions/sources.
7. Exports `cleaned.csv`, `cleaned.json`, `schema.json`, `cleaning-log.csv`,
   `issues.json`, `unit-conversions.csv`, `duplicates.json`, `report.md`.
8. `imputed_count` is always 0.

## Status rules

- `empty`: no extraction table.
- `partial`: no rows, unknown unit, key conflict, or any warning/error.
- `ok`: cleaned rows with only informational flags.
- A `partial` result still contains the complete cleaned table and review list.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | triggers, schema, workflow, method, limits |
| `scripts/run.py` | mapping, parsing, conversion, dedupe, outliers, artifacts |
| `scripts/validate.py` | schema/log/duplicate/imputation checks |
| `scripts/selftest.py` | messy CSV + empty test |
| `scripts/reading_common.py` | shared IO/validation helpers |
| `references/method.md` | rule/unit details |
| `references/output-contract.md` | schema |
| `references/failure-modes.md` | missing/unknown/conflict handling |
| `examples/mini_case.json` | synthetic case |
| `examples/mini_extraction.csv` | synthetic messy table |
| `examples/expected.md` | expected synthetic output |

## Self-check

```bash
python scripts/selftest.py
```

Expected: `SELF-TEST PASS`. The synthetic CSV has 12 rows: synonyms, `NA`, `<5`,
`10-20`, `1,23`, `500 µg/mL` and `0.5 g/L` (both -> `500 mg/L`), an unknown unit
(`furlong`), an exact duplicate, a duplicate key and a key conflict, plus an
out-of-range value. The test checks null preservation, bounds, conversion,
duplicate statuses, `imputed_count=0`, `status: partial`, validator exit 0 and
an empty-input branch.

## Limits

- Exact synonym maps only; no fuzzy/ontology matching.
- Finite unit table; unknown units are not guessed.
- Temperature offset not applied in v1.
- No scientific adjudication of conflicting values.
- Extraction records are not original experimental data.
- No imputation, no row deletion, no wide-to-long melt.

## Maintenance

Version 1.0.0. Add units in `*_UNITS`, synonyms in `SYNONYMS`, rules in the
`rules` list; rerun `selftest.py`.

No credentials, no network, no author-specific files.
