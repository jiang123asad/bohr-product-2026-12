# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` is invented. The proposal and 7 prior works are
synthetic.

## Claim verdicts

| Claim | Type | Closest prior | Coverage | Verdict | Confidence |
|---|---|---|---|---|---|
| C1 hybrid process + random forest | method | W3 | 69% | incremental | 0.65 |
| C2 validate across 12 trials | validation | W4 | 63% | incremental | 0.55 |
| C3 25% error reduction | performance | W1 | 63% | unclear | 0.35 |

- C1: W3 already combines a process-based model with a random forest, but at
  regional scale; the proposal adds field-scale prediction. Overlapping, not
  identical.
- C2: W4 has 12 long-term temperate field trials but does not validate a hybrid
  model. Overlapping method/data context, incremental.
- C3: W1 reports a random-forest error of 12%, but no prior reports the
  proposal's 25% reduction. The proposal supplies no evaluation evidence, so the
  claim is `asserted_without_evidence` and cannot be judged novel.

## Project

`incremental`, confidence 0.55, scoped to 7 prior works.

`counts_by_verdict`: novel 0, incremental 2, not_novel 0, unclear 1.

## Missing evidence

1. C3 numeric performance claim has no proposal evidence or evaluation plan.
2. No evaluation/validation plan supplied.

## Boundary

`global_novelty_claim: false`, `live_search: false`, scope names the 7-work
corpus. No prior DOI was invented.

## Not covered

No live prior-art/patent search, no legal novelty, no semantic entailment, no
quality/feasibility judgement, no official score or baseline comparison.
