# Method — design-based statistics

## 1. Design detection

The planner checks, in order:

1. explicit `analysis_plan.design`;
2. a subject column plus pre/post columns → `paired`;
3. a subject column plus a repeated factor → `repeated`;
4. one categorical group with 2 levels → `two_group`;
5. one categorical group with 3+ levels → `multi_group`;
6. one numeric outcome and one numeric predictor → `trend`;
7. two categorical variables → `association`.

Every inferred field is written to `stats_plan.json` with
`inferred: true`; the agent can override it.

## 2. Duplicate policy

Only rows identical on all analysis columns are removed. The removed row ids and
the count are reported. Near-duplicates are retained; the Skill does not decide
that two close measurements are the same observation.

## 3. Assumption checks

| Assumption | Check | Small-sample caveat |
|---|---|---|
| normality | Shapiro-Wilk (3≤n≤5000) or D'Agostino | low power; non-significance ≠ proof |
| equal variance | Levene (median-centred) | sensitive to unequal n |
| paired differences normal | Shapiro-Wilk on differences | same |
| independence | design statement | cannot be tested from the data alone |
| expected counts | all cells ≥5 for chi-square | otherwise Fisher (2×2) or collapse |
| linearity (trend) | residual pattern / Spearman fallback | reported, not hidden |

A failed check changes the test (e.g. Welch instead of Student, Mann-Whitney
instead of t). An unknown check is reported and the conservative test is used
only when the plan allows it.

## 4. Test statistics

- Student t: `t = (m1-m2) / sp*sqrt(1/n1+1/n2)`, `df=n1+n2-2`.
- Welch t: `t = (m1-m2)/sqrt(s1²/n1+s2²/n2)`, Welch–Satterthwaite df.
- Paired t: `t = mean(d)/(sd(d)/sqrt(n))`, `df=n-1`.
- Mann-Whitney U: normal approximation with tie correction; exact for small n
  when scipy is available.
- Wilcoxon signed-rank: normal approximation with tie correction.
- One-way ANOVA: `F = MS_between/MS_within`; effect `eta² = SS_between/SS_total`.
- Welch ANOVA: `C.welch_anova` in `common.py`.
- Kruskal-Wallis: `H` with tie correction; Dunn post-hoc with Holm.
- Chi-square: Pearson `X²`; Cramér's V `= sqrt(X²/(n*min(r-1,c-1)))`.
- Fisher exact: 2×2 only; odds ratio with Woolf CI (add 0.5 if a zero cell).
- Pearson/Spearman: Fisher z CI for Pearson; bootstrap-free asymptotic CI for
  Spearman is reported only when n≥10.

## 5. Effect sizes and CIs

| Effect | Formula | CI |
|---|---|---|
| Hedges g | `(m1-m2)/sp * J`, `J=1-3/(4(n1+n2)-9)` | noncentral t or normal approximation |
| rank-biserial | `1 - 2U/(n1*n2)` | bootstrap/SPSS-free asymptotic, flagged |
| eta² | `SS_between/SS_total` | reported without CI in small samples |
| omega² | `(SS_between-(k-1)MS_within)/(SS_total+MS_within)` | reported as point estimate |
| Cramér's V | `sqrt(X²/(n*min(r-1,c-1)))` | bootstrap only if requested |
| odds ratio | `(a*d)/(b*c)` | Woolf log CI |

A CI is never fabricated when the sampling distribution is unavailable; the row
says `ci_unavailable` and why.

## 6. Multiplicity

- Confirmatory family = tests explicitly named in the plan.
- Default correction: Holm.
- Exploratory screening: Benjamini-Hochberg allowed, labelled.
- The family size, method and adjusted p-values are written to `tests.csv` and
  `stats_plan.json`.
- A test outside the family is labelled `exploratory` and is not used to support
  a confirmatory claim.

## 7. Exact p-values

`p` is stored as a float with at least 4 significant digits. The report prints
the numeric value; `p<0.05` is never used as a substitute. If the p-value is
below the floating-point resolution, it is reported as `<1e-300` with the test
statistic and df, not as zero.

## 8. Determinism

No random procedure is used for the default tests. Bootstrap CIs, if enabled,
use a fixed seed recorded in `stats_plan.json`.
