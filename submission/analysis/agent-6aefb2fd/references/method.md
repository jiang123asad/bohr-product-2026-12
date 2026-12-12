# Method — reproducible multistep analysis

## 1. DAG

```
ingest -> clean -> analyse -> visualise -> report
                     |             |
                     +--> report <--+
```

`analyse` contains both descriptives and the design-appropriate test; a failed
test does not delete the descriptives. `visualise` depends on `clean` and can run
even when `analyse` skips a group comparison.

Each node writes:

- `status` (`completed`, `skipped`, `blocked`, `failed`, `partial`);
- `inputs` and `outputs` (relative paths);
- `duration`;
- `error` or `reason`, if any.

## 2. Ingest

- discover the first readable table from `data_files` or the input directory;
- record path, SHA-256, sheet, rows, columns, detected types;
- no type coercion beyond numeric/date detection.

## 3. Clean

- remove exact duplicate rows; count and record them;
- keep missing values; declare the analysis column set;
- report complete-case n;
- no imputation.

## 4. Analyse

- per-group n, mean, SD, median, IQR, min, max, missing;
- if no group column: overall descriptives only, `analyse` `skipped`, reason;
- if a group has n<2: descriptive only, test skipped;
- test selection follows the statistics Skill's conservative rules;
- exact p, effect size and 95% CI; if scipy is missing, `missing_capability`.

## 5. Visualise

- semantic chart selection (bar with CI for group means, line for ordered time,
  scatter for association, box for distribution);
- units and n in labels; editable SVG + PNG if matplotlib is available;
- if matplotlib is missing: `05_figure_spec.json` still written, node `skipped`,
  report says no figure.

## 6. Claim ledger

Every report sentence that contains a result gets an id:

```json
{
  "id": "C001",
  "text": "The treatment group mean was 12.4 mg/L (n=14).",
  "value": 12.4,
  "artifact": "intermediate/03_analysis.json",
  "locator": "groups.treatment.mean",
  "status": "supported"
}
```

Verification:

1. resolve `locator` in `artifact` (dot path or list index);
2. compare the resolved value with `value` (numeric tolerance 1e-9 or exact
   string);
3. if unresolved or unequal → `unsupported`; remove the sentence from
   `report.md` and list it under `unsupported`.

A `value=None` claim is allowed only when the locator resolves to an explanatory
string (e.g. "no group column detected").

## 7. Determinism

- `--seed` defaults to `20261212`; stored in `run_manifest.json`.
- Group order is sorted by label.
- Floating-point summaries use Python's native float and fixed rounding.
- Two runs with the same input and seed produce identical `01_cleaned.csv` and
  `claim_ledger.json` (the manifest timestamps and durations differ).

## 8. Manifest

`run_manifest.json` records:

- seed, start/end UTC, duration;
- Python version, platform, library versions (`numpy`, `scipy`, `matplotlib`);
- input paths and SHA-256;
- command line (input/out/stage);
- node status summary.

This is enough to reproduce the run and to see which dependency was missing.

## 9. Stop rule

A node may be `skipped` or `blocked`; the pipeline never invents a value to keep
the DAG "complete". The overall status is `partial` when any node is skipped or
blocked, or when a claim is unsupported.
