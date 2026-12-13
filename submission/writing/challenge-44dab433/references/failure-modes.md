# Failure modes

challenge-44dab433

| # | Situation and behaviour |
|---|---|
| 1 | No manuscript: `status: empty`; do not generate a paper. |
| 2 | No evidence records: specific limitations still stay; generic caveats are removed; `uncertainty` says that external support was unavailable. |
| 3 | A caveat contains a number or citation: block the deletion and keep the sentence; list the block in `rationale.csv`. |
| 4 | A repeated limitation appears twice: keep the first, remove the later duplicate, and record both locators. |
| 5 | A span is ambiguous: keep it and mark `flag`; do not guess that it is redundant. |
| 6 | `--edits` is a no-op, truncates unrelated findings, leaves any proposed edit unapplied, or deletes a necessary limitation: reject it and return the complete deterministic revision with `partial` and `edits_rejected`. |
| 7 | An accepted agent rewrite differs from the deterministic wording: report final counts and the complete final sentence, not a stale baseline replacement or character-diff fragment. |
| 8 | A lock-section bullet says "Keep `exact text` unchanged": only the inline-code source excerpt is locked; the instructional prose is not a second missing lock. |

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
