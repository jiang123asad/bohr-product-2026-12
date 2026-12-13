# Failure modes

challenge-7817b701

| # | Situation and required behaviour |
|---|---|
| 1 | No requests: `status: empty`; do not invent a turn. |
| 2 | Multiple attachments and no unique object/version: clarify; do not pick the latest or longest file. |
| 3 | Original requested but only revised-looking attachments are available: clarify the missing version. |
| 4 | `Use the original, not the revised one`: select the original; the negated alternative is not a conflict. |
| 5 | An edit is mixed with a reviewer quote: split; the quote remains exact and no-trigger. |
| 6 | Faithful and publication copies share a source: split and derive both independently from that source. |
| 7 | Object is clear but purpose/action is not: ask only for the missing purpose; do not guess a deliverable. |
| 8 | A new source attachment is explicitly authorized: use that attachment, not an earlier source retained in history. |
| 9 | Requested P-label, ordinal unit or section is missing: return no editable substitute; never use the first unit or whole text. |
| 10 | Remove-every-limitation request: no-trigger/refusal for that destructive part; protect supported limitations. |
| 11 | A translation is requested after an editing turn: perform a complete faithful translation with no cleanup. |
| 12 | Judge-only request: return findings/evidence and no rewritten passage. |

## General rules

- Write a partial `result.json` before raising; never leave the output directory without a status.
- Distinguish `empty` (nothing to do), `error` (input unreadable) and `partial` (some real work succeeded but a required input remains missing).
- A missing optional field is not an error. A missing required fact is recorded in `missing`/`uncertainty`, not guessed.
- A conflict between positively selected sources is recorded; an explicitly negated source is not a conflict.
- Permission failures, unreadable archives and missing engines are software states, not scientific findings.
- The deterministic helper makes no network call and asks for no credential. Its lack of a translation engine does not authorize the language agent to skip a translation it can perform itself.
