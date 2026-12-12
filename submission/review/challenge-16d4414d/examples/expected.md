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
