# Failure modes

challenge-4ca18f1d

| # | Situation and behaviour |
|---|---|
| 1 | No term pair: `status: empty`; do not generate a glossary from general knowledge. |
| 2 | A CSV has no recognizable header: treat the first two columns as source and target only if they are non-empty; otherwise report the file as unreadable. |
| 3 | A source term appears with two targets in one domain: keep both, flag a conflict, and add a pending entry. |
| 4 | A target is missing: keep the source row, mark it pending, and never call a machine-translation service. |
| 5 | A definition is missing: keep the attested pair, mark `definition_status: missing`, and list it in `missing`. |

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
