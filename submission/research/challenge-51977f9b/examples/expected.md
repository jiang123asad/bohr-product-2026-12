# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` is invented for pipeline testing. Records, DOIs and
effects are synthetic.

## Expected flow

| Stage | Count | Detail |
|---|---|---|
| Identified | 10 | all records |
| Duplicates removed | 1 | R009 same DOI as R001 |
| Screened | 9 | |
| Excluded at title/abstract | 4 | R003 (E1 incubation), R005 (E2 review), R006 (E3 leaching), R008 (I5 year) |
| Full text assessed | 5 | R001, R002, R004, R007, R010 |
| Excluded at full text | 1 | R007 `fulltext_not_available` |
| Included | 4 | R001, R002, R004, R010 |

Equations: 10 = 1 + 9; 9 = 4 + 5; 5 = 1 + 4.

## Included studies

| ID | Design | Effect | Direction |
|---|---|---|---|
| R001 | field experiment, randomized | +18% (p=0.02) | increase |
| R002 | meta-analysis of 42 field studies | +12% (95% CI 6–18) | increase |
| R004 | field experiment, depth | +9% topsoil; no change subsoil | mixed |
| R010 | field experiment | no significant change (p=0.62) | no_effect |

Vote count: 2 increase, 1 mixed, 1 no effect. `meta_analysis: false`.

## Risk of bias

Four rows, six domains each. R001 has `selection: low` and `attrition: low` from
the randomized design/no-missing sentence; R002 is `unclear` overall with a note
that AMSTAR was not performed; R004/R010 are mostly `unclear` because the abstract
does not report the domains.

## Boundary fields

`snapshot_only: true`, `live_search: false`, `dual_human_screening: false`;
the search log has `supplied: true`.

## Not covered

No real database search, no dual screening, no pooled effect, no GRADE, no
official score or baseline comparison. Those belong to the platform's fixed cases.
