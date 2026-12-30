# Expected result — synthetic multistep fixtures

Engineering tests only; not scientific results and not answers to the formal cases.

## Fixtures

- `examples/mini_case.json` + `examples/mini_step.csv`: 31 rows, three groups
  (Control / DrugA / DrugB), one exact duplicate, two `NA` outcome values.
- `examples/mini_nogroup_case.json` + `examples/mini_nogroup.csv`: no group
  column, to exercise the stop rule.
- `examples/mini_outlier_case.json` + `examples/mini_outlier.csv`: 16 rows, two
  groups, header unit `response_mg_L`, one `NA`, one extreme value (99.0 in row
  17), one non-normal group, and `cleaned_data` / `report` as string contract
  fields.
- `examples/mini_auto_case.json` + `examples/mini_auto.csv`: no `analysis_plan`;
  18 rows, integer-coded `class` (1/2/3) and outcome-like name `response_score`
  to exercise the name / integer-code heuristics.
- `examples/mini_assoc_case.json` + `examples/mini_assoc.csv`: no group column,
  12 rows, two numeric features (`marker_a`, `marker_b`) and `response` to
  exercise the association screen and the scatter figure.

## Expected — grouped case (`mini_case.json`)

| Item | Expected |
|---|---|
| input rows / columns | 31 / 4 |
| after exact dedup | 30 |
| complete outcome rows | 28 |
| missing outcome rows | 2 |
| outliers flagged | 0 |
| DAG steps | 5/5 completed |
| claims | 18, all supported, 38 locator checks |
| contract checklist | 5/5 ok |
| audit_report / result.audit | `ok: true` |
| validator | `ok: true`, exit 0 |
| cleaned CSV | 30 rows × 5 columns, unique non-empty `__source_row` |
| unit table | `response` undeclared (reported as raw column values) |
| determinism | cleaned CSV and claim text/value/tokens identical across two runs |
| test | Shapiro-Wilk normal in all groups → Welch ANOVA |
| missing / anomalies | `missing` has `missing_values` (2 rows) and `missing_plan`; `anomalies` empty |

## Expected — no-group case (`mini_nogroup_case.json`)

| Item | Expected |
|---|---|
| status | `partial` |
| analyse node | `skipped` |
| test | not run; reason in `03_analysis.json` |
| report | explicitly says no group column, no between-group test, no p-value |
| missing | `missing_column` (role group) + `missing_plan` |
| anomalies | `step_skipped` for `analyse` |
| claims | only supported descriptive / data / figure claims remain |
| figure | histogram of 6 observations |
| audit / validator | `ok: true` |

## Expected — unit + outlier case (`mini_outlier_case.json`)

| Item | Expected |
|---|---|
| input rows | 16 |
| complete outcome rows | 15 |
| missing outcome rows | 1 |
| header units | `response_mg_L` → `mg/l`; `time_h` → `h`; others undeclared |
| outliers | `rule: modified_z`, `n_screened: 15`, `n_flagged: 1`; flagged `{source_row: 17, value: 99.0, score: 12.9075}`; retained |
| anomalies | `outlier` for source row 17; `missing` has `missing_values` |
| normality | Control normal, Treated non-normal (Shapiro p = 1.261e-06) → Mann-Whitney U |
| test | U = 0.0, p = 0.00144578, rank-biserial = -1, median difference = -4.95 mg/l |
| claims | 19, all supported, 36 locator checks |
| contract checklist | 7/7 ok; `cleaned_data` = `intermediate/01_cleaned.csv`, `report` = summary string |
| status / audit / validator | `ok` / `ok: true` / `ok: true` |
| report | states `mg/l`, `Mann-Whitney U`, `Flagged row 17` |

## Expected — auto selection case (`mini_auto_case.json`, no `analysis_plan`)

| Item | Expected |
|---|---|
| selection | outcome `response_score` (`heuristic_name`); group `class` (`heuristic_integer_code`) |
| rows | 18 input, 18 complete, 0 duplicates, 0 missing, 0 outliers |
| test | Shapiro-Wilk normal in all three classes → Welch ANOVA (F = 1643.14, df = 9.806, p = 4.0965e-13, eta squared = 0.9946) |
| claims | 17, all supported, 37 locator checks |
| figure / contract | `bar_with_ci`, n = 18; contract 5/5 ok |
| status / audit / validator | `ok` / `ok: true` / `ok: true` |

## Expected — association case (`mini_assoc_case.json`, no group)

| Item | Expected |
|---|---|
| selection | outcome `response` (`heuristic_name`); group none |
| analyse node | `completed`; no between-group test; `associations_screened: 2` |
| associations | `marker_a` rho = 1, p = 0, n = 12 pairs; `marker_b` rho = 0.6154, p = 0.03317, n = 12 pairs (sorted by abs rho) |
| figure | `scatter` of `marker_a` vs `response` with OLS line, n = 12 |
| claims | 15, all supported, 26 locator checks |
| report | mentions `Spearman` and `No group column`; no `Exact p-value` line |
| status / audit / validator | `ok` / `ok: true` / `ok: true` |

## Claim ledger shape (as written by v1.1)

```json
{
  "claims": [
    {
      "claim_id": "C011",
      "section": "Analysis",
      "text": "Group `Control`: n=7, mean=10.13 mg/l, SD=0.2138 mg/l, median=10.2 mg/l.",
      "value": 7,
      "unit": "rows",
      "source": "intermediate/03_analysis.json",
      "locator": "descriptives.0.n",
      "checks": [
        {"artifact": "intermediate/03_analysis.json", "locator": "descriptives.0.n", "value": 7, "sig": 4, "token": "7", "unit": null},
        {"artifact": "intermediate/03_analysis.json", "locator": "descriptives.0.mean", "value": 10.12857142857143, "sig": 4, "token": "10.13", "unit": "mg/l"}
      ],
      "status": "supported",
      "verification": "4/4 locator checks resolved"
    }
  ],
  "unsupported": []
}
```

## Reproduce

```bash
python -X utf8 -B scripts/selftest.py        # SELF-TEST PASS
python -X utf8 -B scripts/test_audit.py      # PASS audit
sh examples/run_example.sh                   # run.py + audit.py + validate.py + selftest on mini_case
```

Exact numbers depend on the synthetic fixtures; `selftest.py` asserts the row
counts, units, outlier flag, completed steps, claim support, contract
checklist, determinism, stop rule, tamper detection, auto selection provenance
(heuristic and task-text), association screen, CLI override, validator and
audit exit codes. `test_audit.py` covers the pure helpers including
`task_plan_from_text`, `integer_coded`, `looks_like_data_row` and header-less
CSV reading.
