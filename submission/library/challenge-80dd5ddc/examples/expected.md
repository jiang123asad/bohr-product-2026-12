# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` and `examples/fixtures/library/` are invented for
pipeline testing. The documents, values and p-values are synthetic.

## Expected answers

| Q | Expected | Source |
|---|---|---|
| Q1 | 16 jars per temperature in the final protocol | `protocol_v2` (and the results sentence) |
| Q2 | conflicting: 32% increase, p=0.03 vs no significant difference, p=0.21; `CF001` unresolved | `results`, `summary` |
| Q3 | not validated in the field | `results`, `notes` |
| Q4 | `not_in_library`; missing terms application/nitrogen/optimal/rate | none |
| Q5 | 12 jars in protocol v1 | `protocol_v1` |
| Q6 | LI-870 analyzer | `results` |

Global: `status: partial`; 5 answered, 1 not_in_library, 1 conflict; every answer
sentence has `source_id`, `locator`, verbatim `quote`, `evidence_id`.

## Why

- Q1's scope is "latest version" and v2 supersedes v1; citing v1 would be the
  classic version error.
- Q5 explicitly asks for v1, so the old version is the correct source and the
  answer discloses that it is superseded.
- Q2's two documents talk about the same week-4 comparison with opposite
  polarity. The Skill keeps both and marks the conflict unresolved rather than
  choosing by recency or document order.
- Q4 has no query term in any document, so no citation is possible. The answer
  must not use general agronomic knowledge.

## Not covered

No real paper, no PDF fixture, no baseline comparison, no official score. Those
belong to the platform's fixed cases.
