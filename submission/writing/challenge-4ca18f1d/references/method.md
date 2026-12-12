# Method and decision rules

challenge-4ca18f1d

## Contract

A Skill for accumulating terminology without guessing. Every target term must be attested in the supplied material; a source term with no target becomes a pending item, and a source term with two attested targets becomes a flagged conflict rather than a silent choice.

## Pipeline

1. Collect explicit term records first, then parse CSV/TSV headers, Markdown tables, JSON term lists and explicit inline pairs. Only explicit pairs are accepted; do not infer a translation from a parallel sentence.
2. Normalize source, target and domain for comparison: case-fold, collapse whitespace, strip wrapping punctuation and full-width spaces. Preserve the display form in the output.
3. Deduplicate on normalized source + target + domain. Merge evidence ids, forbidden variants, definitions and examples; keep the highest-confidence row and record how many rows were merged.
4. Detect conflicts on normalized source + domain with more than one attested target. Keep every attested row, set `status: conflict`, assign a conflict group, lower confidence to low, and write one pending entry with all candidates. Do not choose a winner.
5. Treat the same source term in a different domain as domain-specific, not a conflict.
6. A source term with no target becomes `status: pending`, reason `no_attested_target`; no translation is generated.
7. Attach a source locator and evidence quote to every term. Mark a missing definition as `definition_status: missing` and list it in `missing`.
8. Assign deterministic `T0001` ids after sorting by normalized source, domain and target.

## Thresholds

| Rule | Value |
|---|---|
| Dedup key | normalized source + target + domain |
| Conflict key | normalized source + domain with more than one target |
| Pending reasons | no_attested_target | conflict | unread |
| Confidence | high for an explicit table row with definition, medium for a pair-only or inline row, low for a conflict or unverified row |
| Status partial | any pending term, conflict group or missing definition |

## Boundaries

- No source material contains the target term; the Skill will not machine-translate or guess.
- The task is general translation of a manuscript; use a faithful translation workflow.
- The task is to verify a term against a live database or the web; this Skill is offline.

## Why these rules

The rules are deliberately conservative. A false positive (removing a
meaningful expression or inventing a translation) is worse than a false
negative, because the author can always remove more, but cannot recover a
deleted condition, number or citation. Every uncertain case is therefore
`flag`/`preserve`/`needs_review`/`pending`, not an automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. Ids are assigned in input
order or sorted order, never from a random seed or wall-clock timestamp.
