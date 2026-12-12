# Method and decision rules

challenge-308a6fdc

## Contract

A Skill for turning research materials into a traceable draft. Every factual sentence keeps a source locator; an unsupported citation or number is left as an explicit placeholder, never filled by guesswork.

## Pipeline

1. Read every supplied material and split it into stable units: `M01` for a document, `P01` for a paragraph and `S01` for a sentence. The same id is used everywhere.
2. Classify each unit as result, method, background, limitation, interpretation, conclusion or reference metadata. Classification uses cue words and the material's declared type; a unit with no cue becomes background rather than a result.
3. Assign units to the requested sections using the outline first, then section aliases and unit type. A unit is used once; the same sentence is not copied into two sections.
4. Compose only from supplied sentences. Do not add a transition, interpretation, number or citation that is not in the materials. A missing section becomes `[AUTHOR INPUT NEEDED: ...]`.
5. Write a ledger row for every factual sentence. The row carries the material id, a verbatim quote, the locator and `supported`, `placeholder` or `unsupported` status.
6. Check numbers and citations independently. Every number in the draft must occur in the materials; every citation must be present in the materials or be marked `[CITATION NEEDED: ...]`.
7. When the author supplies an edited manuscript with `--edits`, re-run the ledger and number/citation checks against it instead of replacing the evidence trail silently.

## Thresholds

| Rule | Value |
|---|---|
| Unit ids | M01/P01/S01, stable across the run |
| Claim support | verbatim overlap with a material unit; no paraphrase-only support |
| Number check | set difference, not multiset subtraction, so repeated numbers are not double-counted |
| Status ok | all sections present, all claims supported, no missing number or citation |
| Status partial | placeholder or unsupported item exists, or the agent draft is only partly traceable |

## Boundaries

- The task is copy-editing an existing manuscript, removing AI-like prose or cleaning defensive language; those need a span-level editor.
- The task asks for a literature search, a new experiment or citations that are not in the supplied materials.
- The task requires LaTeX compilation or a PDF; use the LaTeX package.

## Why these rules

The rules are deliberately conservative. A false positive (removing a
meaningful expression) is worse than a false negative (leaving a stylistic
problem), because the author can always remove more, but cannot recover a
deleted condition, number or citation. Every uncertain case is therefore
`flag`/`preserve`/`needs_review`, not an automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. Ids are assigned in input
order or sorted order, never from a random seed or wall-clock timestamp.
