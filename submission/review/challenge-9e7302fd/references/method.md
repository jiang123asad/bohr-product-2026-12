# Method — methods and statistics review

## 1. Unit and locators

The manuscript is segmented once into paragraphs and sentences. Each sentence gets a
locator `manuscript#p<page>/§<section>/¶<para>/s<index>`. `run.py` and
`validate.py` consume the same shared sentence blocks; neither re-splits an already
located sentence. Multiple sentences in one paragraph therefore retain distinct
`s1`, `s2`, ... locators and verbatim quotes. Issues and checklist entries point at
these locators. "Not reported" issues have no locator and no quote.

For completeness checks, explicit labels such as `Outcome A` / `Outcome B` delimit
local result contexts, including multiple labels in one sentence. Unlabelled
sentences in one paragraph remain together to avoid splitting one result across
sentences. Contexts never borrow effect sizes, CIs or result-level assumptions
from another labelled outcome. A generic Methods assumption statement may apply
study-wide; a result attached only to Outcome A may not clear Outcome B.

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
- 90% / 95% / 99% CI and other explicit numeric CI levels, plus generic confidence
  interval wording; numeric levels are emitted separately in `ci_levels`;
- assumption cues (normality, homogeneity, equal variance, independence, Shapiro,
  Levene, Bartlett, residual diagnostics, overdispersion, proportional hazards).

Comparison operators are retained (`=0.03`, `<0.001`). Validity is operator-aware:
`p = 0.000` and `p > 1` are impossible, whereas an upper bound such as `p < 1.2`
is not misclassified as `p = 1.2`.

A separate conservative consistency review fires only when one additive estimate,
one bounded 95% CI and one exact p-value occur in the same local scope; the
estimate lies inside its CI, the CI excludes 0, and p > 0.05. One-sided,
resampling, Bayesian/credible-interval and otherwise ambiguous multi-estimate
contexts are skipped. The medium issue asks the author to verify the outcome,
model, adjustments, rounding and two-sided test. It is not an impossible-value
finding, not a recomputation, and not proof of error.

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
| local result test without its own/generic Methods assumption check | statistics | low |
| no statistical reporting | statistics | medium |
| operator-aware impossible p (e.g. p=0.000, p>1, p<0) | reporting | high |
| local significance result without its own effect size | effect_size | medium |
| local effect size without its own CI | effect_size | low |
| same-estimate 95% CI excludes 0 but exact p > 0.05 | reporting | medium (manual consistency review) |
| multiple outcomes, no correction | multiplicity | medium |
| observational design, no confounding adjustment | design | medium |
| meta-analysis, no heterogeneity/publication bias | statistics | medium |

Most design/reporting rules fire at most once per manuscript. Invalid p-values fire
per offending sentence; local assumption and effect/CI completeness rules fire per
outcome/result context. An invalid-p-only context does not also receive a missing-
effect issue, avoiding double-counting the impossible p-value itself.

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

## 10. Reporting coverage facets

`sample_size_basis` looks for a sample-size calculation/estimation, power analysis,
power target or anticipated effect. `variable_definitions` looks for operational
definitions, measurement or coding statements. Both return `pass` with a real
locator or `not_reported` without one. They are presence-only facets: they do not
prove adequacy for every variable, and missing facets do not independently create
issues or make a clean RCT partial.

## 11. Severity and status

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

## 12. Determinism

Issues are emitted in a fixed rule order (design, sample, randomization,
blinding, missing, statistics, p-values, effect size, multiplicity, design-specific).
Ids follow that order. Only `change_records[].at` varies.

## 13. External design references

Two GitHub projects informed this iteration; neither is executed or bundled:

- [MicheleNuijten/statcheck](https://github.com/MicheleNuijten/statcheck) — pairs a
  reported p-value with its accompanying statistic/df and distinguishes ordinary
  from decision-changing inconsistencies. This Skill retains that local-pairing
  principle but does not recompute p-values under its reporting-only boundary.
- [cran/effectcheck](https://github.com/cran/effectcheck) — conservative,
  assumption-aware consistency checking, explicit assumptions/uncertainty, and
  cautious CI treatment. This informs the same-estimate CI/p manual-review cue and
  its medium (not high/impossible-value) severity.
