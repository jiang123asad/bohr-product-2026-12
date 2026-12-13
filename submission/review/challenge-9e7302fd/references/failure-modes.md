# Failure modes — methods and statistics review

## Input

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| Empty manuscript | `status: empty` |
| Only an abstract | review what is reported; missing domains flagged |
| Sections as dict/list | converted to `# Heading` blocks; locators keep section names |
| Declared PDF missing/unreadable/without text | `status: partial`, source and manuscript `not_checked`; no fabricated review |
| No design | medium issue; `not_reported` |
| No sample size | medium issue; no invented n |
| No statistical reporting | medium issue; no invented test or p-value |
| No missing-data statement | medium issue, not proof of data loss |
| No blinding statement | medium issue, not proof of bias |

## Rules

| Situation | Behaviour |
|---|---|
| p = 0.000 | high, impossible probability; recommend p < 0.001 |
| Operator-aware impossible bound (`p = 1.2`, `p > 1`, `p < 0`) | high |
| Upper bound `p < 1.2` | retained as `<1.2`; not an impossible-p high |
| p-value without test | medium |
| test without assumption check | low |
| multiple outcomes without correction, including `No Bonferroni`/unadjusted | medium |
| multiple imputation reported | missing-data handling passes, unless negated |
| significance without effect size | medium |
| Outcome A complete, Outcome B missing its own effect size/CI/result-level assumption | local B issue; A is not borrowed |
| 90% or 99% CI | recognized and numeric level stored in `ci_levels` |
| same additive estimate, 95% CI excludes 0, exact p > 0.05 | medium conservative manual consistency review; not proof of error |
| ambiguous/multi-estimate, one-sided, bootstrap/permutation or Bayesian CI/p context | no automatic CI/p inconsistency issue |
| missing sample-size basis or variable-definition facet | `not_reported` facet only; no automatic clean-RCT failure |
| effect size without CI | low |
| min independent n < 3; technical replicates excluded | high |
| non-random allocation | high |
| observational design without adjustment | medium |
| meta-analysis without heterogeneity | medium |

Do not silently drop a domain because the manuscript is observational. Use
`not_applicable` only where the design makes it irrelevant (e.g. blinding in a
qualitative study).

## Taxonomy

- Severity: `high`, `medium`, `low`, `info`.
- Checklist: `pass`, `concern`, `not_reported`, `not_applicable`.
- Overall: `high`, `medium`, `low`, `not_assessable`.

A high-severity issue is a reporting-risk flag, not an allegation of misconduct.

## Validation failures

`validate.py` fails on:

- an issue locator that does not resolve;
- a quote not verbatim at the locator;
- a high issue without a locator;
- an invalid domain/severity/checklist status;
- a checklist `concern` without a same-domain issue;
- severity counts or overall that do not recompute;
- a p-value or test name not present in the manuscript;
- a stats row locator/quote or explicit CI-level mismatch;
- a reporting-facet locator that does not resolve, or a passing facet without one;
- `status: ok` with issues;
- contract not preserved verbatim.

## What is never done

- No raw-data re-analysis, no p-value recomputation, no power calculation.
- No invented sample size, test, p-value, effect size or locator.
- No statement that a missing report proves misconduct.
- No full CONSORT/STROBE/ROBINS-I or GRADE appraisal.
- No judgement of novelty, importance or ethics.
- No official score or baseline claim.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.