# Method — methods and statistics review

## 1. Unit and locators

The manuscript is segmented once into paragraphs and sentences. Each sentence gets a
locator `manuscript#p<page>/§<section>/¶<para>/s<index>`. `run.py` and
`validate.py` consume the same shared sentence blocks; neither re-splits an already
located sentence. Multiple sentences in one paragraph therefore retain distinct
`s1`, `s2`, ... locators and verbatim quotes. Issues and checklist entries point at
these locators. "Not reported" issues have no locator and no quote.

## 2. Design

Current-study statements in Methods (`we conducted`, `this study`, etc.) have
priority, followed by other current-study statements, other Methods statements,
and finally the remaining text. Thus a background RCT does not override a current
cross-sectional design. Within a statement, use the first matching pattern:

| Design | Pattern |
|---|---|
| meta_analysis | meta-analysis, systematic review |
| randomized_controlled_trial | randomized controlled, randomized trial/experiment, RCT |
| cohort | cohort, longitudinal |
| case_control | case-control |
| cross_sectional | cross-sectional, survey |
| field_experiment | field experiment/trial |
| laboratory_experiment | laboratory experiment/incubation, in vitro |
| simulation | simulation, model experiment |
| qualitative | qualitative, interview, focus group |

If none → `not_reported` + medium issue.

## 3. Sample size

Patterns:

```
n = 24        N = 120
24 plots     120 participants
42 studies   16 sites
```

All matches are collected with one extraction/location expression, including
`2 animals` and `24 fields`. The small-sample check uses the minimum **independent**
sample-size mention, not the global minimum: `n = 2 technical replicates` is not an
independent n. If independent n < 3 → high issue at the exact sentence containing
that mention. If only technical/analytical replicate counts are present, the unclear
independent sample size is a medium issue. No sample size → medium issue. No sample
size is inferred from a p-value or a figure.

## 4. Randomization

- Positive: randomly assigned/allocated, random allocation, randomization.
- Negative: not randomized, non-random.
- If design is RCT/field experiment and neither → medium "not described".
- Observational/qualitative → not applicable.

## 5. Blinding

- Positive: blind, masked, sham.
- Negative: not blind, open-label, unblinded.
- If design is RCT/field/lab experiment and neither → medium "not reported".
- Observational/qualitative → not applicable.

## 6. Missing data

- Positive: no missing, complete data.
- Positive handling: multiple imputation, other imputation, complete-case analysis,
  or last observation carried forward (unless explicitly negated).
- Concern: missing/dropout/excluded/lost to follow-up/withdrawal without a
  handling method.
- Neither → medium "not reported".

## 7. Statistical inventory

For every sentence, capture:

- test names from `TEST_PATTERNS` (t-test, ANOVA, chi-square, regression,
  Mann-Whitney/Wilcoxon, correlation, meta-analysis);
- p-values `p = 0.03`, `p < 0.001`, `p = 0.000`;
- effect-size cues (Cohen's d, Hedges' g, eta squared, odds/risk/hazard ratio,
  beta, R², effect size, mean difference, standardized mean);
- 95% CI / confidence interval;
- assumption cues (normality, homogeneity, equal variance, independence, Shapiro,
  Levene, Bartlett, residual diagnostics, overdispersion, proportional hazards).

Comparison operators are retained (`=0.03`, `<0.001`). Validity is operator-aware:
`p = 0.000` and `p > 1` are impossible, whereas an upper bound such as `p < 1.2`
is not misclassified as `p = 1.2`.

## 8. Issue rules

| Rule | Domain | Severity |
|---|---|---|
| no design | design | medium |
| no sample size | sample_size | medium |
| min independent n < 3 (technical replicates excluded) | sample_size | high |
| non-random allocation | randomization | high |
| experimental design, no randomization statement | randomization | medium |
| experimental design, no blinding statement | blinding | medium |
| explicitly not blinded | blinding | medium |
| no missing-data statement | missing_data | medium |
| missing/exclusions without handling | missing_data | low |
| p-value without test | statistics | medium |
| test without assumption check | statistics | low |
| no statistical reporting | statistics | medium |
| operator-aware impossible p (e.g. p=0.000, p>1, p<0) | reporting | high |
| significance without effect size | effect_size | medium |
| effect size without CI | effect_size | low |
| multiple outcomes, no correction | multiplicity | medium |
| observational design, no confounding adjustment | design | medium |
| meta-analysis, no heterogeneity/publication bias | statistics | medium |

Each rule fires at most once per manuscript, except invalid p-values, which fire
per offending sentence.

## 9. Checklist

Domains: design, sample_size, randomization, blinding, missing_data, statistics,
multiplicity, effect_size, reporting.

- `pass`: explicit positive evidence.
- `concern`: a rule fired.
- `not_reported`: relevant but no statement.
- `not_applicable`: design makes the domain irrelevant.

Every `concern` has a same-domain issue. `statistics` and `reporting` are `pass`
when their own rules produce no issue; issues in unrelated domains do not make
`reporting` concerning. `No Bonferroni`, `unadjusted p-values`, and equivalent
negations are absence of correction, not positive multiplicity evidence.

## 10. Severity and status

```
overall = not_assessable if no text
        = high if any high
        = medium if any medium
        = low otherwise (including a clean review with text)
status = partial if issues or unchecked sources else ok
       = empty if no text and no declared source failed
       = partial if no text and a declared source is not_checked
```

Severity reflects reporting risk, not the truth of the finding. A high-severity
issue (e.g. n=2) means the reported inference is not credible as stated; it is not
an accusation.

## 11. Determinism

Issues are emitted in a fixed rule order (design, sample, randomization,
blinding, missing, statistics, p-values, effect size, multiplicity, design-specific).
Ids follow that order. Only `change_records[].at` varies.
