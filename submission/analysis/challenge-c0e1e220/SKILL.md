---
name: design-based-statistics
description: Choose and run a defensible statistical analysis for a supplied experimental table. It infers or accepts the design (two-group, multi-group, paired, repeated-measures, categorical association), checks assumptions, reports exact p-values with effect sizes and confidence intervals, applies a stated multiplicity correction, separates confirmatory from exploratory claims, and writes a reproducible analysis plan. Use when a task provides measurements and asks for hypothesis tests, group comparisons, associations, assumption checks, power/sample-size reasoning, p-value correction, or a statistical report.
---

# Design-based statistical analysis

This Skill starts from the design, not from a favourite test. It records what
was compared, what was measured, what assumptions were checked, which test was
chosen and why, and what the result does and does not support. Every p-value is
reported exactly (not as `p<0.05`), with an effect size and a confidence interval
where the design allows one.

## When to use

Use when the input contains:

- a tabular dataset with an outcome and at least one group, subject, time or
  categorical variable;
- a design description or analysis plan (optional; the script can infer a
  conservative baseline);
- a request for group comparison, paired comparison, trend, association,
  assumption checking, multiplicity correction, or a statistical report.

Typical triggers: `statistical analysis`, `hypothesis test`, `p-value`,
`effect size`, `confidence interval`, `ANOVA`, `t-test`, `chi-square`,
`paired`, `repeated measures`, `multiple comparisons`, `统计检验`, `显著性`,
`效应量`, `置信区间`, `多重比较`.

Do not use for: causal identification from observational data, prediction
modelling, or data cleaning. Those are separate Skills.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | data path, optional `analysis_plan` (`outcome`, `group`, `subject`, `pre`, `post`, `design`, `mode`, `multiplicity`, `alpha`), optional contract |
| `/input/task.md` | no | analysis question and design context |
| supplied data | yes | CSV/XLSX/SQLite/JSON table(s) |

If the plan is absent, the script infers columns conservatively and records every
inference as `to_confirm`. It does not silently turn a repeated-measures design
into an independent-groups test.

## Outputs

| File | Purpose |
|---|---|
| `report.md` | human-readable methods, results, assumption checks, limitations |
| `tests.csv` | one row per test: hypothesis, test, statistic, df, exact p, adjusted p, effect size, CI, n, direction, confirmatory/exploratory |
| `descriptives.csv` | group-level n, mean, SD, median, IQR, min, max, missing |
| `assumptions.csv` | each assumption, check, statistic, pass/fail/unknown, action taken |
| `stats_plan.json` | the design, columns, test choices, alpha, multiplicity and mode actually used; editable for a second pass |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty, sources |

## Workflow

### 1. Prepare a baseline

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --stage prepare
```

The baseline selects a design-appropriate test, removes only exact duplicate
rows, checks assumptions and writes all artifacts.

### 2. Review the plan and assumptions

Read `stats_plan.json`, `assumptions.csv` and `report.md`. Confirm:

- outcome, group, subject and pre/post columns;
- design (`independent`, `paired`, `multi_group`, `trend`, `association`);
- confirmatory vs exploratory mode;
- alpha and multiplicity family;
- whether the assumption check passed, failed, or is unknown.

### 3. Write an explicit plan

Save `/app/work/stats_plan.json`:

```json
{
  "design": "paired",
  "outcome": "score",
  "subject": "participant_id",
  "pre": "baseline",
  "post": "followup",
  "mode": "confirmatory",
  "alpha": 0.05,
  "multiplicity": "holm"
}
```

`--stage finalize` merges this into the case plan and reruns the analysis.

### 4. Finalise

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --stage finalize \
  --work /app/work
```

### 5. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` recomputes the reported tests from the raw data where possible,
checks exact p-values, effect-size/CI arithmetic, multiplicity adjustment,
duplicate removal and contract preservation.

## Method and rubric

1. **Design first.** Infer or accept one of:
   - independent two-group;
   - independent multi-group;
   - paired pre/post;
   - repeated measures / mixed;
   - trend;
   - categorical association.
2. **Exact duplicates only.** Rows identical on all analysis columns are removed
   and counted; near-duplicates are not silently dropped. Row accounting is
   reported.
3. **Descriptives before tests.** n, missing, mean, SD, median, IQR, min, max per
   group. A group with n<2 is not tested.
4. **Assumption checks.**
   - normality: Shapiro-Wilk when 3≤n≤5000, otherwise D'Agostino;
   - variance homogeneity: Levene;
   - paired differences: normality of differences;
   - independence: design statement, not a data test;
   - expected counts for chi-square;
   - each check is `pass`, `fail`, or `unknown`; the action taken is recorded.
5. **Test selection.**
   - two independent groups, normal + equal variance: Student t; unequal
     variance: Welch t; non-normal: Mann-Whitney U;
   - paired, normal differences: paired t; otherwise Wilcoxon signed-rank;
   - 3+ groups, normal + equal variance: one-way ANOVA; unequal: Welch ANOVA;
     non-normal: Kruskal-Wallis with Dunn post-hoc;
   - categorical: chi-square; expected count <5: Fisher exact (2×2);
   - trend: Pearson or Spearman with CI;
   - repeated measures: mixed model only if the design and dependency structure
     are stated; otherwise report the limitation and use a subject-level
     summary.
6. **Effect sizes.** Hedges g for mean differences, rank-biserial or r for
   non-parametric tests, eta-squared/omega-squared for ANOVA, Cramér's V for
   association, odds ratio with CI for 2×2. Every effect size has a CI when the
   sampling distribution is available.
7. **Exact p-values.** Report the numeric p to at least 4 significant digits;
   very small values use scientific notation. Never replace a p-value with
   `p<0.05`.
8. **Multiplicity.** The default family is the set of confirmatory tests in the
   plan. Holm is the default; Benjamini-Hochberg is allowed for exploratory
   screening. The family size and method are written to `stats_plan.json`.
9. **Confirmatory vs exploratory.** A test is confirmatory only when the plan
   names the outcome, contrast and direction before analysis. Everything else is
   exploratory and must be labelled; exploratory p-values are not promoted to
   confirmatory claims.
10. **No p-hacking.** The Skill does not try multiple tests and pick the smallest
    p. If the design is ambiguous, it reports the ambiguity and the conservative
    choice.

### Quality bar

- A second analyst can reproduce every test from `stats_plan.json` and the raw
  data.
- Every test row has n, statistic, df, exact p, effect size and CI (or an
  explicit reason why a CI is not defined).
- Every assumption check has a pass/fail/unknown status and an action.
- Multiplicity-adjusted p-values are present whenever more than one
  confirmatory test is reported.

## Failure handling

| Situation | Action |
|---|---|
| No data table | `status: empty`; list searched paths |
| No outcome column | `status: partial`; write descriptives and `missing`; do not invent an outcome |
| One group only | descriptives only; no group test; state why |
| n<2 in a group | exclude from test; report |
| Zero variance | test not defined; report `zero_variance`; no p-value |
| Paired subjects unmatched | fall back to independent analysis only with explicit warning; otherwise partial |
| Missing values | complete-case analysis per test; report n used and missing; no imputation |
| Design ambiguous | conservative choice + `to_confirm`; no confirmatory claim |
| scipy missing | exact p unavailable; report `missing_capability`; do not fabricate p |
| Multiplicity family empty | no adjustment; state it |
| All tests exploratory | adjusted p still reported; `mode: exploratory` |

## Limits

- The Skill does not establish causality from observational data.
- It does not replace a pre-registered analysis plan or a statistician's review.
- It does not impute missing data or model complex dependency structures beyond
  the stated design.
- Normality tests have low power in small samples; a non-significant Shapiro
  test is not proof of normality.
- Effect-size CIs use asymptotic approximations unless stated otherwise.

## Minimal synthetic example

`examples/mini_case.json`, `examples/mini_stats.csv` and
`examples/mini_paired.csv` are engineering fixtures. The self-test reports:

- 16 rows, 1 exact duplicate removed, 15 analysed;
- independent two-group comparison, exploratory mode;
- exact p-value and multiplicity-adjusted p;
- effect size with 95% CI;
- paired analysis with n=10 pairs.

See `examples/expected.md`. These are synthetic results, not a scientific claim.
