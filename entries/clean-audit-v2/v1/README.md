# data-cleaning-audit

Auditable cleaning for experimental tables without silent imputation.

## What it does

- reads CSV, XLSX, SQLite and JSON tables;
- applies a data dictionary and per-column work order, with dictionary
  number/date/text labels taking precedence over inferred types;
- uses the header/dictionary unit as the source when a work order sets a
  different target unit;
- separates empty, declared missing, sentinels, censored values and non-numeric
  cells;
- classifies exact/key/near duplicates and key conflicts;
- converts units reversibly and records the factor/offset;
- checks physical bounds and robust outliers without auto-deleting them;
- logs whitespace trimming, numeric-format normalisation and in-cell unit
  stripping in `transform_map.csv` as well as `cleaning_log.csv`;
- writes row-level logs, before/after schemas and a human-readable QC report.

The output directory and the input case file are excluded from table discovery,
so repeated runs do not ingest their own artifacts.

## Install / run

No installation beyond Python 3.10+ and the standard library. `pandas`,
`openpyxl` and `numpy` are optional; if a reader is missing, the Skill reports
the missing capability instead of pretending the file was read.

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare
# edit /app/work/work_order.json
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage finalize --work /app/work
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

## Files

| File | Role |
|---|---|
| `SKILL.md` | trigger, interface, workflow, method, limits |
| `scripts/run.py` | cleaning engine |
| `scripts/validate.py` | independent checks |
| `scripts/selftest.py` | synthetic end-to-end test |
| `scripts/common.py` | shared readers/parsers/result builder |
| `references/method.md` | algorithms and rules |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | what can go wrong and how it is handled |
| `examples/` | synthetic fixture and expected result |

## Design boundaries

The Skill does not decide which of two conflicting units is scientifically
correct, does not impute by default, and does not treat an outlier flag as a
deletion rule. Near-duplicate matching is conservative and may miss semantic
duplicates.

## Synthetic example

`examples/mini_case.json` and `examples/mini_data.csv` are an engineering
fixture, not a scientific dataset. See `examples/expected.md` for the expected
counts.
