# Method and decision rules

ai-53cb5f80

## Contract

A Skill for separating a formal pattern match from an editing problem. It never rewrites; it makes a contextual decision for every candidate and protects expressions that carry definition, method order, scope or evidence strength.

## Pipeline

1. Collect candidates from an explicit `candidates` list or auto-detect features when no list is supplied; record whether the list was explicit or generated.
2. Annotate the section and nearby context for each candidate: definition, method sequence, condition/scope, evidence limitation, conclusion boundary, negation, quotation, numeric qualification, contrast, inference, epistemic modality or ordinary connective.
3. Choose the primary function by priority: protected functions first (definition, method order, condition scope, evidence limitation, conclusion boundary, negation, quotation, numeric qualification), then contrastive connective, inference, modality, apposition, ordinary connective.
4. Apply type-specific decision rules. A formulaic transition before a real contrast is `preserve`; an empty triad that repeats two items is `must_fix`; an inflated claim is `must_fix` unless it is a quoted or definitional statement; a hedge is `preserve` when it marks genuine uncertainty and `must_fix` when it is a double hedge.
5. Emit a binary verdict: `revise` for must_fix, `author_choice` for optional, `keep` for preserve. Include a reason code and a concrete handling direction.
6. Merge multiple em-dash decisions for one candidate into a single row with an `occurrences` count.
7. Never edit the manuscript. The output is a decision record, not a replacement draft.

## Thresholds

| Rule | Value |
|---|---|
| Decision labels | must_fix | optional | preserve |
| Binary verdict | revise | author_choice | keep |
| Protected functions | definition, method_order, condition_scope, evidence_limitation, conclusion_boundary, negation_scope, quoted_text, numeric_qualification |
| Reason codes | M1 meaning, M2 clarity, M3 tone, M4 context, P1-P7 protected functions |
| Status partial | a candidate has no matched context, or an author decision is required |

## Boundaries

- The task asks for a rewritten manuscript; use the faithful editor.
- No candidate list and no manuscript is supplied.
- The request is a legal/medical disclaimer, a verbatim quote or a reviewer-response letter.

## Why these rules

The rules are deliberately conservative. A false positive (removing a
meaningful expression) is worse than a false negative (leaving a stylistic
problem), because the author can always remove more, but cannot recover a
deleted condition, number or citation. Every uncertain case is therefore
`flag`/`preserve`/`needs_review`, not an automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. Ids are assigned in input
order or sorted order, never from a random seed or wall-clock timestamp.
