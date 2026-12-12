# Expected result — synthetic statistics fixtures

Engineering test only; not a scientific result.

## Fixtures

- `examples/mini_stats.csv`: 16 synthetic rows, two groups, one exact duplicate.
- `examples/mini_paired.csv`: 10 synthetic subject pairs.
- `examples/mini_case.json`: case with `output_contract`.

## Expected

| Item | Expected |
|---|---|
| input rows | 16 |
| exact duplicates removed | 1 |
| rows analysed | 15 |
| design | independent two-group |
| mode | exploratory |
| tests | one group comparison (+ paired analysis when the paired fixture is used) |
| p-value | numeric, exact, in [0,1] |
| adjusted p | present (Holm/BH family) |
| effect size | Hedges g with 95% CI |
| paired n | 10 |

## Expected files

`report.md`, `tests.csv`, `descriptives.csv`, `assumptions.csv`,
`stats_plan.json`, `result.json`.

## Expected `tests.csv` shape

```csv
analysis,kind,outcome,group,method,statistic,df,p_exact,p_adjusted,multiplicity,n_used,n_missing,effect_type,effect_value,effect_ci_low,effect_ci_high,mode,alpha,significant,significant_adjusted,interpretation
A1,two_group,score,treatment_vs_control,Welch t,...,...,0.0xxxx,0.0xxxx,holm,15,0,hedges_g,...,...,...,exploratory,0.05,...
```

The exact statistic and p depend on the fixture values; `selftest.py` asserts the
counts and that the p/CI are present, not a particular scientific conclusion.
