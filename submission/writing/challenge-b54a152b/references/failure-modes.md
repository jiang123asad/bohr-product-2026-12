# Failure modes

challenge-b54a152b

| # | Situation and behaviour |
|---|---|
| 1 | No records and no outline: `status: empty`; do not write a generic discussion. |
| 2 | An outline item is marked unverified: suppress it, exclude it from evidence, list it in `suppressed`, and do not turn it into a defect. Outline prose is never drafted merely because it exists. |
| 3 | A record contains both a finding and a vague caveat: keep the finding, remove the caveat, and record the span in the lint report. |
| 4 | A caveat contains a number: never delete the number; keep the sentence or rewrite it without losing the value. |
| 5 | An agent-supplied `--edits` draft adds an unsourced sentence or changes section structure: reject the whole candidate before entry, keep the safe baseline, record `blocked_before_entry`, and return `partial`. |
| 6 | Chinese `*_zh` detections use the same canonical decisions and evidence exceptions as English; no rule is left at a permanent `needs_review` fall-through merely because of language. |
| 7 | Empty/error result shells validate without `discussion.md`; non-empty runs still require the body, claims and direct evidence rows. |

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
