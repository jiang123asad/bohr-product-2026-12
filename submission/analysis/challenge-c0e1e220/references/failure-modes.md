# Failure modes — design-based statistics

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No data | discovery empty | `status: empty`; searched paths | fabricate rows |
| No outcome | no numeric column / plan field | descriptives only; `partial`; list missing | invent an outcome |
| One group | group cardinality <2 | no group test; report | compare group to itself |
| Group n<2 | complete cases <2 | exclude; report | test with n=1 |
| Zero variance | SD=0 in both groups | no test; `zero_variance` | divide by zero or report p=1 |
| Design ambiguous | no subject/group mapping | conservative test + `to_confirm` | silently treat paired as independent |
| Paired mismatch | subject counts differ | report; fall back only with warning | drop unmatched subjects silently |
| Missing values | nulls in outcome/group | complete-case per test; report n and missing | mean/median imputation |
| Non-normal | Shapiro p<α | rank test or Welch; record action | ignore and run t-test |
| Unequal variance | Levene p<α | Welch/rank; record | assume equal variance |
| Chi-square expected <5 | expected table | Fisher (2×2) or collapse; report | report invalid chi-square |
| scipy missing | ImportError | `missing_capability`; no exact p | invent p-value |
| Multiplicity family empty | no confirmatory tests | no adjustment; `exploratory` | claim confirmatory |
| p-hacking | multiple equivalent tests | one pre-specified path; alternatives reported as exploratory | pick smallest p |
| Contract loss | input contract | copy verbatim; unknown keys null | invent fields |
| Duplicate rows | exact duplicates | remove and count | remove near-duplicates |

## Escalation

- If the design cannot be determined and the result would change the conclusion,
  return `partial` and ask for the subject/group mapping instead of guessing.
- If a group has n<3, report the test but mark the assumption check `unknown`.
- If the outcome is a ratio or percentage with a bounded range, do not assume
  normality; use a rank test or a stated transformation.

## Validation failures

`validate.py` reports:

- a p-value outside [0,1];
- an adjusted p smaller than the raw p;
- an effect CI that does not contain the point estimate;
- a test row with no n;
- a duplicate removal that changes the row count without a log;
- a contract mismatch.
