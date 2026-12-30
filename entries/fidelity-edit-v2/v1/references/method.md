# Method and decision rules

ai-e194e609

## Contract

A Skill for rewriting only the passages the editor marked. It treats a feature hit as a candidate, not a verdict; every change has a span, a rule, a rationale and a meaning-risk flag.

## Pipeline

1. Collect targets from an explicit `targets`/`candidates` list, from numbered `E01 ...` paragraphs or highlighted paragraphs in a docx, or from the paragraphs named in the task. The label prefix of a numbered paragraph stays outside the edited text and is kept on reconstruction; the rest of the paragraph is one replaceable target; unnumbered paragraphs are read-only. If no targets are supplied, process the whole manuscript and say so.
2. Detect eight feature families as character spans: formulaic transitions, empty framing, inflated claims, generic summaries, not-X-but-Y, excessive hedging, empty triads and em-dash overuse.
3. Assign a global feature id (`F0001`...) before any agent override so the ledger is stable.
4. Choose the least invasive action: `rewrite` the span, `delete` the span, `delete_sentence` only when the remaining sentence has no proposition, `keep` when the feature carries meaning, or `flag` when an author decision is needed.
5. Rewrite rules are deterministic and local: collapse double hedges to one modal, turn `not X but Y` into `Y rather than X` when the contrast is real, replace empty triads with the one supported item, remove empty framing, and replace generic summaries with the nearest supported claim.
6. Preserve all numbers, citation strings, negation scope and meaningful epistemic hedges. A rewrite that changes any of these is rejected and the original span is kept with a flag.
7. Write the feature ledger and diff even when no edit is made. `status: ok` requires no fidelity failure and no unresolved flag.
8. The agent may write `/app/work/edits.json` (`targets` full-paragraph replacements, `features` per-span `keep`/`rewrite`/`delete`) and re-run `run.py`; a target override wins for that target and every override still goes through the fidelity report.

Optional `config`/`settings` keys: `language`, `genre`, `tone`, `scope`, `locked_targets` (verbatim), `author_requirements`. They are recorded in `result.json.config_used`; `result.json.scope_check.locked_scope_ok` checks that no paragraph outside the targets changed.

## Thresholds

| Rule | Value |
|---|---|
| Feature families | transition, empty_framing, inflated, generic_summary, not_x_but_y, hedging, triad, em_dash |
| Dedupe priority | inflated / not_x_but_y / triad > hedging > dash > transition > generic |
| Minimal edit | baseline: one span at a time; agent target override: one target paragraph at a time |
| Fidelity | numbers and citation strings unchanged; negation count unchanged or explainable; necessary hedges retained |
| Status partial | a flag, an unresolved fidelity warning, or a target with no replacement |

## Boundaries

- The task only asks whether a feature is a problem; use the triage package instead.
- The task is to draft a new section from materials, or to translate faithfully.
- The target is a legal, medical or safety disclaimer, a verbatim quotation or a reviewer-response letter.

## Why these rules

The rules are deliberately conservative. A false positive (removing a
meaningful expression) is worse than a false negative (leaving a stylistic
problem), because the author can always remove more, but cannot recover a
deleted condition, number or citation. Every uncertain case is therefore
`flag`/`preserve`/`needs_review`, not an automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. Ids are assigned in input
order or sorted order, never from a random seed or wall-clock timestamp.
