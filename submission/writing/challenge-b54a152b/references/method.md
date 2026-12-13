# Method and decision rules

challenge-b54a152b

## Contract

A Skill for writing the discussion from the evidence outward. It decides what kind of statement each record supports before composing prose, so an unresolved question never becomes a study defect and a vague caveat never dilutes a reported finding.

## Pipeline

1. Collect records from `materials`, `research_records`, `records`, `findings`, `observations` or readable documents. Split them into sentence units with a parent record id and locator.
2. Normalize each unit's status: `reported`, `limitation`, `future`, `unverified` or inferred from explicit cues. A status declared in the input wins over a cue.
3. Assign each unit a role: finding, interpretation, background, limitation, future, conclusion or unverified. Numbers and result verbs make a finding; `suggest`/`indicate` makes an interpretation; a design boundary makes a limitation.
4. Run named defensive rules on each candidate sentence *before* composition. Chinese `*_zh` detections are canonicalized to the English category, so both languages share the same keep/remove logic. Remove empty framing and double hedges, suppress unsupported alternative explanations, and clean dangling clauses.
5. Suppress every `unverified` record and unverified outline item and exclude them from the evidence pool. Record them in `suppressed` and `lint_report.csv`; never rewrite one as a defect or let it corroborate another claim.
6. Treat a declared limitation or future record as direct evidence for its own bounded proposition; all other claims are matched with their own text removed. Retain generic future wording only when a recorded recommendation names a gap after the phrase (for example, “further research is needed **to test natural water**”; “further research is needed” alone fails).
7. Apply edits transactionally. If removing a span would lose any number or citation, cancel that edit, preserve the source sentence and mark `needs_review`. Thus the numeric-caveat rule is implemented, not merely documented.
8. Compose non-empty sections in order: Principal findings, Interpretation, Comparison with prior work, Limitations, Future directions, Conclusion. Explicit `language: zh` localizes the six labels without changing canonical section ids or evidence mappings.
9. Write the clean body with headings only; keep source markers in a separate annotated copy. Populate `claim_map`, `evidence` and `evidence_log` with record id, locator, direct quote and claim id, then run D1-D8.
10. For optional `--edits`, require identical non-empty section structure and an exact supported source/baseline mapping for every sentence. Run the same linter with the same direct-source exceptions before admission. Any failure rejects the whole candidate, retains the deterministic baseline, adds `blocked_before_entry` audit rows and forces `status: partial`.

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

## Concrete rules and exceptions

| Rule | Automatic pre-entry action | Exception / audit behaviour |
|---|---|---|
| Empty framing, paired hedges | Remove the frame or collapse the pair | Preserve any number/citation; otherwise the finding remains |
| Unsourced alternative / generic caution / resource disclaimer | Remove an unsupported candidate, including a sentence-initial dangling caveat clause | A declared limitation or verified evidence match is `necessary`; a reported resource constraint stays; a numeric/citation loss cancels the edit |
| Generic future work | Remove when no research object/action follows | A recorded recommendation with a named gap is `necessary` |
| Vague qualifier | Remove only when no specific scope condition is present | Keep explicit population, setting and tested-condition qualifiers |
| Unverified record/outline item | Suppress before composition and exclude from evidence | Keep only in the audit log; never convert to a defect |
| Optional agent draft | Atomically accept only mapped, structure-preserving sentences | On any failure, keep the safe baseline and record `blocked_before_entry` |

The validator independently re-reads the input and checks every evidence quote,
claim id and locator. `empty` and `error` result shells are valid without a
manuscript; a rejected agent candidate is not a structural error in the safe
fallback, but its run remains `partial`.

## External software references

- [proselint](https://github.com/amperser/proselint): its README documents named checks, exact spans and replacement fields in structured results, plus granular check selection. This package adopts those software-design ideas with deterministic local rules; it does not import proselint or treat its style checks as scientific evidence.
- [write-good](https://github.com/btford/write-good): its README documents suggestions with `index`/`offset`, individually selectable checks and whitelist exceptions (for example, `read-only`). This package likewise separates detection from decision and encodes exceptions explicitly rather than banning every hedge, passive construction or qualifier.

Both repositories are references only. There is no third-party runtime
dependency, no network access and no claim that either tool can determine
scientific necessity.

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
