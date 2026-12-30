# Method — reproducible multistep analysis

## 1. DAG

```
ingest -> clean -> analyse -> visualise -> report
                     |             |          ^
                     +-------------+----------+
```

`analyse` contains descriptives plus the design-appropriate test; a failed test
does not delete the descriptives. `visualise` depends on `clean` and can run even
when `analyse` skips a group comparison. `report` depends on `analyse` and
`visualise`.

Each node in `pipeline.json` records:

- `id`, `order`, `status` (`completed`, `skipped`, `blocked`, `failed`, `partial`);
- `depends_on` and the declared `edges`;
- `inputs` / `outputs` (paths relative to input dir or output dir);
- `input_files` / `output_files`: for every declared path, `{path, sha256, bytes, exists}`,
  stamped after all files are written so any later change breaks the hash check;
- `started_at`, `duration_s`, `detail`, and `error` if any.

## 2. Ingest

- read the data files named in the case when they resolve to a readable table;
  otherwise (or when the named files yield no table) scan the input directory
  (`.csv/.tsv/.txt/.data/.dat/.xlsx/.xlsm/.sqlite/.db/.json`); multiple tables
  are ranked by row count and ties prefer non-generic column names; every
  candidate is listed in `candidate_tables` with the selection rule;
- a header-less numeric export (e.g. a verbatim UCI `iris.data` snapshot) keeps
  its first row as data and gets columns `col_1..col_n` (`reader_notes` records
  this); a label-first header such as `site,2019,2020` is not treated as data;
- record source path, SHA-256, bytes, table name, rows, columns, `reader_notes`;
- `column_profile`: per-column inferred type, missing/censored counts, unique
  count, numeric rate;
- `unit_table`: per-column `{column, base_name, unit, status}`, parsed from a
  header unit suffix (`response_mg_L` → `mg/l`, `time_h` → `h`,
  `sepal length (cm)` → `cm`) using the known unit table only; unknown suffixes
  are left untouched and marked `undeclared`. No value conversion is performed.

### 2.1 Outcome / group selection (recorded provenance)

The primary outcome and group are chosen in this priority order and the source
of each is written to `02_clean_summary.json.selection` and `03_analysis.json.selection`:

1. `--outcome` / `--group` CLI flags (`explicit_plan`);
2. explicit `analysis_plan` (or case aliases `outcome`/`response`/`target`,
   `group`/`treatment`/`factor`) (`explicit_plan`);
3. task text mention (`task_text`): a numeric column named in the task within
   six tokens after an outcome cue (`compare`, `difference`, `effect`,
   `relationship`, `affecting`, `outcome`, …) or directly before `differ`/`vary`/
   `depend on`; a group column needs a preposition (`by`, `across`, `between`,
   `among`, `per`, `within`) or a following `groups`/`classes`/`species` cue
   and must be categorical or integer-coded;
4. deterministic heuristics: categorical column (preferred names `group`,
   `treatment`, `condition`, `arm`, `cohort`, `class`, `species`, `category`,
   else the first categorical column); integer-coded low-cardinality columns
   (`2..12` distinct integers) whose name is group-like (`class`, `target`,
   `label`, `grade`, `cluster`, …) (`heuristic_integer_code`); outcome by
   name hint (`strength`, `response`, `score`, `target`, `value`, `yield`, …)
   else the first numeric non-group column.

Ambiguous or missing cues fall through to the next level; nothing is guessed
from domain labels.

## 3. Clean

- remove exact duplicate rows (case-insensitive trimmed tuple over table columns);
  count them and keep the first occurrence;
- write every kept row to `01_cleaned.csv` with a unique `__source_row` that
  points back to the original file row / SQLite row number;
- keep missing values; classify them (`empty`, `declared`, `sentinel`,
  `censored_lower`, `censored_upper`, `non_numeric`) and report complete-case n;
- no imputation;
- outlier screen on complete outcome values: modified z-score
  `0.6745*(x - median)/MAD > 3.5`; when `MAD == 0` fall back to `1.5*IQR`; when
  n < 3 the screen is `insufficient_n`. Flagged rows keep their values and stay
  in the primary analysis; they are listed in `02_clean_summary.json.outliers`
  and in `result.anomalies`. The screen is a flag, not a verdict.

## 4. Analyse

- per-group n, mean, SD, median, Q1, Q3, min, max;
- if no group column: overall descriptives; when scipy is available and other
  numeric features exist, an exploratory Spearman rank-correlation screen of
  the outcome against every other numeric column (n ≥ 3 complete pairs,
  non-constant, sorted by |rho|, top 5 printed as claims, `associations` and
  `associations_screened` stored in `03_analysis.json`); the node completes
  when the screen ran, and stays `skipped` with a reason when there is nothing
  to screen; no between-group test is ever claimed;
- if a group has n<2: descriptive only, test skipped;
- Shapiro-Wilk per group at alpha=0.05; all normal → Welch t-test (2 groups) or
  Welch ANOVA (>2); otherwise Mann-Whitney U or Kruskal-Wallis;
- report exact p (not `p<0.05`), test statistic, df where defined, effect size
  (Cohen d, rank-biserial, eta squared or epsilon squared), 95% CI for the mean
  difference (Welch t) or median difference (Mann-Whitney U);
- `03_analysis.json` stores `alpha`, `exploratory`, `normality`, `descriptives`,
  `groups`, `test`, `outcome_unit`; `04_test.json` stores the test object or `{}`.

## 5. Visualise

- semantic chart selection: bar with mean ± 1.96 SE error bars plus jittered
  points for group means (labels show n and the outcome unit); when there is no
  group and the association screen ran, a scatter of the strongest feature
  against the outcome with an OLS trend line and the Spearman rho/n in the
  title (`chart: scatter`, `association` block in the spec); histogram when
  there is neither a group nor a screened feature; editable-text SVG + 300 dpi
  PNG when matplotlib is available;
- `05_figure_spec.json` records `chart`, `n`, `dpi`, `outcome`, `group`, `unit`,
  `x`/`y` labels, `error_bars`, `groups` summary (or `association`), `rendered`,
  `reason`;
- if matplotlib is missing: `05_figure_spec.json` is still written, the node is
  `blocked`, the report says no figure was drawn.

## 6. Claim ledger and numeric back-check

Every report sentence that contains a result gets an id and one or more checks:

```json
{
  "claim_id": "C011",
  "section": "Analysis",
  "text": "Group `Control`: n=7, mean=10.13 mg/l, SD=0.2138 mg/l, median=10.2 mg/l.",
  "value": 7,
  "unit": "rows",
  "source": "intermediate/03_analysis.json",
  "locator": "descriptives.0.n",
  "method": "grouped descriptive statistics",
  "checks": [
    {"artifact": "intermediate/03_analysis.json", "locator": "descriptives.0.n", "value": 7, "sig": 4, "token": "7", "unit": null},
    {"artifact": "intermediate/03_analysis.json", "locator": "descriptives.0.mean", "value": 10.12857142857143, "sig": 4, "token": "10.13", "unit": "mg/l"},
    {"artifact": "intermediate/03_analysis.json", "locator": "descriptives.0.sd", "value": 0.21380899352993937, "sig": 4, "token": "0.2138", "unit": "mg/l"},
    {"artifact": "intermediate/03_analysis.json", "locator": "descriptives.0.median", "value": 10.2, "sig": 4, "token": "10.2", "unit": "mg/l"}
  ],
  "check_results": [{"artifact": "...", "locator": "...", "resolved": 7, "ok": true}],
  "status": "supported",
  "verification": "4/4 locator checks resolved"
}
```

Verification (run.py before writing the report, audit.py and validate.py again
on disk):

1. resolve each check `locator` in its `artifact` (dot path + list index for
   JSON; `rows`, `n_columns`, `row:<i>:<col>` for CSV);
2. compare the resolved value with `check.value` (numeric tolerance 1e-9
   relative; exact string; `null` checks require the locator to resolve);
3. recompute `fmt_num(value, sig)` and require it to equal `check.token`, the
   exact token printed in the claim text;
4. strip backticked identifiers (column, group and file names) from the text;
   every remaining number must equal some check token, otherwise `uncited_number`;
5. require the legacy primary `value`/`source`/`locator` to equal their matching
   check;
6. if any check fails, the claim becomes `unsupported`, is removed from
   `report.md`, and is listed under `Unsupported or unverified statements`,
   `claim_ledger.json.unsupported`, `result.missing`, `result.anomalies` and
   `result.uncertainty`.

Units: every check that reports outcome values carries the header unit from
`00_ingest.json.unit_table`; `audit.py` rejects any claim or check unit that
differs from the declared header unit (`rows`, `observations`, `count` are
exempt). Undeclared units are reported as raw column values with a claim and a
limit line.

## 7. output_contract self-check

`ResultBuilder.apply_contract` maps contract keys through a fixed alias table
(`pipeline`, `claim_ledger`/`ledger`, `counts`, `analysis`, `test`, `figure`,
`report`/`report_md`/`summary`, `manifest`, `ingest`, `clean_summary`, `missing`,
`anomalies`, `uncertainty`, `evidence`, `sources`, `artifacts`,
`cleaned_data`/`cleaned`, `contract_checklist`, `audit_report`, `audit`,
`change_records`, …), then tries a produced file whose name matches the key, and
otherwise keeps the key with `null` and records it as unmapped.
`common.check_contract` then verifies presence and declared type
(`object|dict|map`, `array|list|table`, `string|text|markdown|path|file`,
`number|float`, `integer|int`, `boolean|bool`, `any`) and flags empty values.
The checklist is written to `contract_checklist.json` and embedded in
`result.json.contract_checklist`; any failed field downgrades `status` to
`partial` and is listed in `uncertainty`. `audit.py` recomputes the checklist
from the final `result.json` and fails if it differs from the stored one.

## 8. Determinism

- `--seed` defaults to `20261212`; stored in `run_manifest.json` and `pipeline.json`.
- Group order is sorted by label; column order is the input header order.
- Floating-point values are stored unrounded; only the printed token is rounded
  to `sig` significant digits (`fmt_num`).
- Two runs with the same input and seed produce identical `01_cleaned.csv` and
  identical claim text/value/tokens.

## 9. Manifest

`run_manifest.json` records seed, Python and library versions (`numpy`, `scipy`,
`matplotlib`, skill version), input paths + SHA-256, `node_status`, start UTC,
duration, command (input/out/stage/outcome/group) and `caveats` (limit lines).

## 10. Stop rule

A node may be `skipped` or `blocked`; the pipeline never invents a value to keep
the DAG "complete". Overall status is `partial` when any node is skipped/blocked,
a claim is unsupported, a contract field failed, or the audit did not pass.
