# Method and decision rules

challenge-44dab433

## Contract

A Skill for the revision pass on a finished discussion. It treats every defensive span as a decision: keep it because it carries a real boundary, remove it because it carries no evidence, or rewrite it because the claim is broader than the data.

## Pipeline

1. Locate the manuscript from `manuscript`, `draft`, `text`, a named manuscript file, or the longest prose document. Locate evidence records separately; do not let the manuscript support its own caveats.
2. Detect defensive spans: empty framing, double hedges, unsourced alternative explanations, generic caution, generic future work, vague qualifiers, resource disclaimers, overgeneralized claims and repeated limitations.
3. Classify each span against the evidence. A specific design limitation or negative result is `necessary`; an unsourced alternative explanation is `redundant`; an item the materials mark unverified is `unverified`; an ambiguous span is `needs_review`.
4. Keep every necessary limitation, including one that has no defensive phrase of its own. Add it to the rationale as `retained_limitation` so the author can see it was checked.
5. Patch only authorized source ranges and never alter locked text. If case/task scopes conflict, use the task scope and return `partial`. Standalone boilerplate is removed whole; when it shares a sentence with a substantive finding or genuine uncertainty, isolate an explicit clause boundary and preserve the other proposition. If no safe boundary exists, retain rather than leave a purpose fragment. Collapse double hedges to one modal. Never apply a generic `none`/`all` → `the tested` replacement: retain and flag a universal claim unless an explicit safe scope is available.
6. Run a per-sentence multiset fidelity guard: if an edit would remove any occurrence of a repeated or unique number/citation, block the edit and record why. Never trade a datum for smoother prose.
7. Check that every necessary limitation survives, numbers/citations retain their multiplicities, and all changed bytes lie inside the authorized range and outside locks. `status: ok` requires fidelity, retention and scope/lock checks to pass.
8. For `--edits`, compare the candidate with the original using absolute source offsets. Reject a no-op, an unapplied proposed edit, a change outside actionable defensive sentences, any retained/flagged-span change, or loss of a necessary limitation. Reconcile accepted final actions and counts; an alternative rewrite records the complete final sentence (`replacement_scope: sentence`). The validator repeats these checks independently and also requires `text == manuscript == revised_manuscript == main_result == revised.md`.

## Thresholds

| Rule | Value |
|---|---|
| Keep | specific design limitation, negative result, genuine uncertainty, scope condition, reported constraint |
| Remove | empty framing, double hedge, unsourced alternative, generic caution, generic future work, repeated disclaimer |
| Rewrite | double hedge; a caveat with an explicit safe local rewrite |
| Fidelity guard | number/citation occurrence multisets before must be contained in after; otherwise block |
| Status partial | a flagged/needs_review span, an unverified removal, a blocked edit, a scope/lock conflict or a failed retention check |

## Finalist hardening

- Material support is selected within one evidence record, never by pooling generic
  words from unrelated records. Nested `materials`/`records` containers and files
  under `materials/` are included without allowing manuscript self-support.
- Repeated limitations require bidirectional token overlap, so a later sentence
  that adds a population, comparison or constraint is not deleted as a duplicate.
- Chinese double hedges, generic caution and future-work phrasing share the same
  canonical decisions as their English counterparts. Negative-result protection
  covers explicit no-difference/no-effect statements in both languages.
- Multiple exact excerpts, paragraph lists, line lists and section selectors in
  one instruction are unioned. Narrative structural locks resolve to source
  intervals; their instruction prose is not mistaken for literal manuscript text.
- Agent revisions may remove whitespace adjacent to an authorized deleted
  paragraph, but not a neighboring proposition. `counts.blocked` counts blocked
  rationale rows and is independently recomputed by the validator.

## Boundaries

- The manuscript does not exist yet; use the discussion drafter.
- The request is only to judge whether a span needs editing; use the triage or routing Skill.
- The text is a legal/medical safety disclaimer, a verbatim quotation or a reviewer-response letter.

## External rule-design sources

Consulted 2026-12-13; only two design practices were carried into this Skill:

1. **Vale separates check, scope, message and optional action.** Its rule documentation treats a match and its fix as distinct decisions (https://vale.sh/docs/styles; repository: https://github.com/errata-ai/vale, redirecting to `vale-cli/vale`). Here, `proposed_action` is therefore distinct from the final `action`, and a diagnostic never counts as an applied edit until the final source-byte audit passes.
2. **write-good reports exact `index`/`offset` plus a reason and supports whitelist exceptions.** See its API and extension interface (https://github.com/btford/write-good#api and https://github.com/btford/write-good#extensions). The rationale likewise carries absolute source offsets and explicit reasons; task/case locks and retained/flagged spans act as local exceptions rather than global disabling of a rule.

## Why these rules

The rules are deliberately conservative. A false positive (removing a
meaningful expression or inventing a translation) is worse than a false
negative, because the author can always remove more, but cannot recover a
deleted condition, number or citation. Every uncertain case is therefore
`flag`/`preserve`/`needs_review`/`pending`, not an automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. Ids are assigned in input
order or sorted order, never from a random seed or wall-clock timestamp.
