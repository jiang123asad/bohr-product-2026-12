# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` and `examples/fixtures/manuscript.md` are invented.

## Detected

- Design: `randomized_controlled_trial`
- Sample sizes: 2, 24
- Tests: `t-test`
- Stats rows: 3

## Issues

| ID | Domain | Severity | Finding | Locator |
|---|---|---|---|---|
| M001 | sample_size | high | reported n = 2 is too small | Results ¶3 s1 |
| M002 | blinding | medium | blinding not reported | — |
| M003 | missing_data | medium | missing data not reported | — |
| M004 | statistics | low | t-tests without assumption checks | Results ¶2 s1 |
| M005 | reporting | high | impossible p = 0.000 | Results ¶3 s1 |
| M006 | effect_size | medium | significance without effect size | Results ¶1 s1 |
| M007 | multiplicity | medium | five outcomes, no correction | Results ¶2 s1 |

Overall: `high` (2 high, 4 medium, 1 low).

## Checklist

| Domain | Status |
|---|---|
| design | pass |
| sample_size | concern |
| randomization | pass |
| blinding | not_reported |
| missing_data | not_reported |
| statistics | concern |
| multiplicity | concern |
| effect_size | concern |
| reporting | concern |

## Why

- The manuscript reports `n = 2` and `p = 0.000`; both are high-severity because
  the reported inference is not credible as stated.
- Blinding and missing-data handling are absent, not "not applicable": this is an
  intervention experiment.
- Five outcomes are compared with t-tests and no multiplicity correction.
- A p-value is reported without an effect size or confidence interval.

## Not covered

No raw data, no re-analysis, no power calculation, no CONSORT/STROBE/ROBINS-I
appraisal, no misconduct finding, no official score or baseline comparison.
