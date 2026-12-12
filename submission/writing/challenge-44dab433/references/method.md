# Method and decision rules

challenge-44dab433

## Contract

A Skill for the revision pass on a finished discussion. It treats every defensive span as a decision: keep it because it carries a real boundary, remove it because it carries no evidence, or rewrite it because the claim is broader than the data.

## Pipeline

1. Locate the manuscript from `manuscript`, `draft`, `text`, a named manuscript file, or the longest prose document. Locate evidence records separately; do not let the manuscript support its own caveats.
2. Detect defensive spans: empty framing, double hedges, unsourced alternative explanations, generic caution, generic future work, vague qualifiers, resource disclaimers, overgeneralized claims and repeated limitations.
3. Classify each span against the evidence. A specific design limitation or negative result is `necessary`; an unsourced alternative explanation is `redundant`; an item the materials mark unverified is `unverified`; an ambiguous span is `needs_review`.
4. Keep every necessary limitation, including one that has no defensive phrase of its own. Add it to the rationale as `retained_limitation` so the author can see it was checked.
5. Remove redundant spans and repeated limitations sentence by sentence, not paragraph-wide, so a removed caveat does not leave a dangling fragment. Collapse double hedges to one modal. Replace a universal quantifier with the tested scope.
6. Run a per-paragraph fidelity guard: if an edit would remove a number or a citation, block the edit and record why. Never trade a datum for smoother prose.
7. Check that every necessary limitation survives and that numbers and citations are unchanged. `status: ok` requires fidelity and retention to pass.

## Thresholds

| Rule | Value |
|---|---|
| Keep | specific design limitation, negative result, genuine uncertainty, scope condition, reported constraint |
| Remove | empty framing, double hedge, unsourced alternative, generic caution, generic future work, repeated disclaimer |
| Rewrite | overgeneralized universal claim; double hedge; a caveat that can be narrowed without losing meaning |
| Fidelity guard | numbers and citations before must be a subset of after; otherwise block |
| Status partial | a flagged/needs_review span, an unverified removal, a blocked edit or a failed retention check |

## Boundaries

- The manuscript does not exist yet; use the discussion drafter.
- The request is only to judge whether a span needs editing; use the triage or routing Skill.
- The text is a legal/medical safety disclaimer, a verbatim quotation or a reviewer-response letter.

## Why these rules

The rules are deliberately conservative. A false positive (removing a
meaningful expression or inventing a translation) is worse than a false
negative, because the author can always remove more, but cannot recover a
deleted condition, number or citation. Every uncertain case is therefore
`flag`/`preserve`/`needs_review`/`pending`, not an automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. Ids are assigned in input
order or sorted order, never from a random seed or wall-clock timestamp.
