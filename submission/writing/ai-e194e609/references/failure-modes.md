# Failure modes

ai-e194e609

| # | Situation and behaviour |
|---|---|
| 1 | No targets and no manuscript: `status: empty`; do not invent an edit. |
| 2 | A highlighted target cannot be matched to a paragraph: report it in `missing` and process the rest. |
| 3 | A rewrite would delete a number or citation: reject the rewrite, keep the original and mark `meaning_risk: high`. |
| 4 | The agent overrides a feature to `keep`: record the override and do not apply the baseline edit. |
| 5 | Docx has no highlight XML: fall back to the explicit target list; do not guess which runs were marked. |

## General rules

- Write a partial `result.json` before raising; never leave the output directory
  without a status.
- Distinguish `empty` (nothing to do) from `error` (input could not be read) and
  from `partial` (some work succeeded).
- A missing optional field is not an error; a missing required fact is recorded
  in `missing`, not guessed.
- A conflict between two supplied sources is recorded in `uncertainty`; the
  script does not silently choose one.
- Permission failures, unreadable archives and missing engines are reported as
  software state, not as scientific findings.
- The Skill never makes a network call and never asks for a credential.
