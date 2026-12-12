# Method and decision rules

challenge-b54a152b

## Contract

A Skill for writing the discussion from the evidence outward. It decides what kind of statement each record supports before composing prose, so an unresolved question never becomes a study defect and a vague caveat never dilutes a reported finding.

## Pipeline

1. Collect records from `materials`, `research_records`, `records`, `findings`, `observations` or readable documents. Split them into sentence units with a parent record id and locator.
2. Normalize each unit's status: `reported`, `limitation`, `future`, `unverified` or inferred from explicit cues. A status declared in the input wins over a cue.
3. Assign each unit a role: finding, interpretation, background, limitation, future, conclusion or unverified. Numbers and result verbs make a finding; `suggest`/`indicate` makes an interpretation; a design boundary makes a limitation.
4. Run the defensive linter on each candidate sentence *before* composition. Remove empty framing and double hedges, suppress unsourced alternative explanations, and clean dangling fragments.
5. Suppress every `unverified` record and unverified outline item. Record it in `suppressed` and `lint_report.csv` with reason `unverified`; never rewrite it as a defect.
6. Compose the sections in order: Principal findings, Interpretation, Comparison with prior work, Limitations, Future directions, Conclusion. Omit an empty section rather than filling it with generic prose.
7. Write the clean body with headings only; keep source markers in a separate annotated copy. Build the claim map and run D1-D8.

## Thresholds

| Rule | Value |
|---|---|
| D1 | every finding sentence has a record id and locator |
| D2 | every limitation is recorded in the materials |
| D3 | no unverified outline item appears as a defect |
| D4 | no empty framing or double hedge in the draft |
| D5 | no generic future-work boilerplate without a named gap |
| D6 | negative results and design boundaries are retained |
| D7 | every number in the draft occurs in the materials |
| D8 | word count is inside the requested range, or no range was requested |

## Boundaries

- The manuscript already exists and only needs redundant caveats removed; use the defensive-language editor.
- The task is to judge whether a request triggers editing; use the router package.
- The task is terminology, LaTeX or AI-feature editing.

## Why these rules

The rules are deliberately conservative. A false positive (removing a
meaningful expression or inventing a translation) is worse than a false
negative, because the author can always remove more, but cannot recover a
deleted condition, number or citation. Every uncertain case is therefore
`flag`/`preserve`/`needs_review`/`pending`, not an automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. Ids are assigned in input
order or sorted order, never from a random seed or wall-clock timestamp.
