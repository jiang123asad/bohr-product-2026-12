# Output contract — design-based statistics

`result.json` always contains the runtime minimum fields: `case_id`,
`challenge_id`, `status`, `output_contract` (verbatim), `summary`, `artifacts`,
`evidence`, `uncertainty`, `missing`, `sources`, `change_records`, `validation`.
Recognized contract keys are aliased at the top level and listed in
`contract_compliance`.

## `tests.csv`

| Column | Meaning |
|---|---|
| `analysis` | analysis id / outcome label |
| `kind` | `two_group`, `multi_group`, `paired`, `association`, `trend`, `repeated` |
| `outcome` | outcome column |
| `group` | comparison label(s) |
| `method` | exact test name |
| `statistic` | test statistic |
| `df` | degrees of freedom (or `-`) |
| `p_exact` | numeric p-value; never `p<0.05` |
| `p_adjusted` | multiplicity-adjusted p, or `NA` when family size is 1 |
| `multiplicity` | `holm`, `bh`, or `none` |
| `n_used` | complete cases entering the test |
| `n_missing` | cases excluded for missingness |
| `effect_type` | `hedges_g`, `rank_biserial`, `eta2`, `omega2`, `cramers_v`, `odds_ratio`, `r` |
| `effect_value` | point estimate |
| `effect_ci_low` / `effect_ci_high` | 95% CI, blank if unavailable |
| `mode` | `confirmatory` or `exploratory` |
| `alpha` | nominal alpha |
| `significant` / `significant_adjusted` | raw and adjusted decisions |
| `interpretation` | plain-language direction, with the caveat |

## `descriptives.csv`

`analysis, outcome, group, n, missing, mean, sd, se, median, q1, q3, min, max,
range, skewness, kurtosis, mode`

`se` is `sd/sqrt(n)`. `q1/q3` are linear-interpolation quantiles. `skewness` and
`kurtosis` are sample moments; they are descriptive, not tests.

## `assumptions.csv`

`analysis, outcome, group, check, test, statistic, p, conclusion, note`

`conclusion` is `pass`, `fail`, or `unknown`. `note` records the action taken
(e.g. "Welch t used because Levene p=0.012").

## `stats_plan.json`

```json
{
  "design": "two_group",
  "outcome": "score",
  "group": "arm",
  "subject": null,
  "pre": null,
  "post": null,
  "alpha": 0.05,
  "multiplicity": "holm",
  "mode": "exploratory",
  "duplicate_policy": "exact_only",
  "table": "results.csv",
  "inferred": {"group": true, "outcome": true},
  "tests": ["Welch t"],
  "notes": ["No pre-registered plan; all tests are exploratory."]
}
```

## `report.md`

Sections: data and design, descriptives, assumption checks, test results with
effect sizes and CIs, multiplicity, confirmatory/exploratory statement,
sensitivity/limitations. Every result table is generated from the CSV artifacts,
not written by hand.

## Status semantics

- `ok`: at least one test or descriptive analysis completed; assumptions and
  limitations disclosed.
- `partial`: data readable but a design field is missing/ambiguous, or only
  descriptives were possible.
- `empty`: no data rows.
- `error`: unreadable case file.

## Reproducibility

Every test row is deterministic given `stats_plan.json` and the raw file. No
random seed is used except an explicitly requested bootstrap, which stores its
seed in `stats_plan.json`.
