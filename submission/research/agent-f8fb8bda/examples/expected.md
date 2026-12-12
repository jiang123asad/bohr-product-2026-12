# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` and `examples/fixtures/papers/` are invented. Papers,
authors, values and DOIs are synthetic.

## Expected

- 6 papers; 5 sub-questions; 9 evidence items; 9 verified; 0 unverified
- Coverage:
  - SQ1 covered (P1, P2, P3, P4, P6)
  - SQ2 partial (P4 subsoil)
  - SQ3 partial (P5)
  - SQ4 gap (no persistence-beyond-five-years evidence)
  - SQ5 partial (P5 mechanism inference)
- 3 contradictions on the SOC outcome:
  - P3 `no_effect` vs P1 `increase`
  - P3 `no_effect` vs P2 `increase`
  - P3 `no_effect` vs P4 `increase`
- P6 (DOC leaching) is not a contradiction with SOC because the declared outcome
  differs.
- Claims: 7 findings, 4 inferences, 1 gap, 3 contradictions. Every claim has a
  confidence and a non-empty basis.
- `status: partial` because of one gap and thin coverage.

## Why

- P1, P2 and P4 all report an SOC increase; P3 reports no significant change.
  A synthesis that silently averages them would hide the disagreement.
- SQ4 has no paper measuring >5 years, so it is a corpus gap, not a field-wide
  claim.
- P5's mechanism sentence is marked `kind: inference`, so it becomes an inference
  claim rather than a finding.
- P6's outcome is DOC leaching, so it cannot contradict the SOC direction.

## Not covered

No real papers, no live search, no risk-of-bias appraisal, no official score or
baseline comparison. Those belong to the platform's fixed cases.
