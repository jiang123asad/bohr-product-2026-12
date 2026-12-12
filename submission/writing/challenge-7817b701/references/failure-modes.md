# Failure modes

challenge-7817b701

| # | Situation and behaviour |
|---|---|
| 1 | No requests: `status: empty`; do not invent a turn. |
| 2 | A request names multiple attachments and no version: clarify; do not pick the latest silently. |
| 3 | A request says `use the original` but the revised file is the only attachment: clarify the missing version. |
| 4 | A request mixes an edit and a reviewer quote: split; the quote sub-decision must remain no_trigger. |
| 5 | A request asks to remove every limitation: no_trigger with boundary B4; do not send it to the editor. |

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
