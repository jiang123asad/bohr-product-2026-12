# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` and `examples/fixtures/manuscript.md` are invented.

## Section map

5 sections present: abstract, methods, results, discussion, conclusion. 8 claims
in the inventory.

## Issues

| ID | Type | Severity | Sections | Finding |
|---|---|---|---|---|
| C001 | inconsistent_number | high | abstract, results | abstract 18% vs results 15% |
| C002 | number_not_in_results | high | discussion, results | discussion 18% absent from results |
| C003 | scope_contradiction | high | abstract, results | "all soils" vs subsoil null |
| C004 | overgeneralization | high | conclusion | "universally" beyond one site |
| C005 | policy_overreach | medium | conclusion | "should be applied to all soils" |
| C006 | certainty_overclaim | high | abstract, results | "proves" a single-site result |
| C007 | causal_language | medium | discussion | "drives" without mechanism test |
| C008 | causal_language | medium | conclusion | "reverses" without mechanism test |
| C009 | unmeasured_outcome | high | abstract | degradation not measured |
| C010 | unmeasured_outcome | high | conclusion | degradation not measured |

Counts: 10 issues; 7 high, 3 medium, 0 low; overall `high`.

## Checks

| Check | Status |
|---|---|
| abstract_results_numbers | fail |
| discussion_results_numbers | fail |
| methods_results_sample_size | pass (methods n=24, results n=[]) |
| section_presence | pass |

## Claim–evidence ledger

5 summary claims receive conservative candidate links:

| Claim | Status | Evidence | Reason |
|---|---|---|---|
| A01 abstract 18% | contradicted | Results 15% sentence | same-label value differs |
| A02 abstract "proves ... all soils" | not_found | Results "degradation was not measured" | explicit non-measurement |
| A06 discussion 18% | not_found | none | no candidate sentence passes overlap |
| A07 discussion causal claim | not_found | Results "degradation was not measured" | explicit non-measurement |
| A08 conclusion universal claim | not_found | Results "degradation was not measured" | explicit non-measurement |

Counts: 1 contradicted, 4 not_found. None of these `not_found` links creates an
extra issue; each is either already covered by an issue or is a wording gap.

## Clean control

`examples/mini_clean_case.json` + `examples/fixtures/clean_manuscript.md` is an
invented matched walking-program trial with consistent values and explicit
single-site limits. Expected: `status=ok`, 0 issues, `overall=none`, 1 addressed
aim, 0 review gaps.

## Why

- 18% vs 15% is a direct cross-section numeric inconsistency, not a rounding issue
  because both are exact percentages for the same outcome.
- "All soils" is contradicted by the subsoil null result and by the one-site design.
- "Proves" and "universally" are stronger than a single-site p=0.03 result.
- "Drives/reverses degradation" has no mechanism or mediation result.
- "Degradation was not measured" means the outcome claim must be removed, not
  treated as support.

## Not covered

No external fact/citation check, no statistical re-analysis, no causal inference,
no novelty/importance judgement, no official score or baseline comparison.
