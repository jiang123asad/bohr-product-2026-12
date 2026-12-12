# Failure modes

ai-53cb5f80

| # | Situation and behaviour |
|---|---|
| 1 | No candidates and no manuscript: `status: empty`; do not manufacture candidates. |
| 2 | Candidate text cannot be located: keep the candidate, set `locator` to the candidate id, and mark `context: unmatched`. |
| 3 | A candidate has multiple functions: record the primary function and list the secondary ones; do not duplicate the row. |
| 4 | A locked requirement conflicts with a must_fix decision: set `preserve` and record the conflict in `uncertainty`. |
| 5 | No manuscript is supplied: decide from the candidate text alone and state that section context is unavailable. |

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
