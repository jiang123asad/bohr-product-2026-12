# Method and decision rules

challenge-4ca18f1d

## Contract

Build an evidence-grounded Chinese-English terminology database without guessing.
Every target term, abbreviation link and verified quote must be attested in the
supplied material. A source term with no target becomes pending; a source term
with two attested targets becomes a flagged conflict; a term whose quote cannot
be verified keeps an explicit gap.

## Pipeline

1. Resolve the input: a file, or a directory with `input.json` preferred over
   `case.json`; `/input/case.json` remains accepted. Discover referenced and
   shipped materials, but skip a nested sibling case directory with its own
   `input.json`.
2. Collect explicit term records first, then parse nested `terms` / `library`
   lists, dict-of-dicts glossaries, CSV/TSV, Markdown tables, explicit inline
   pairs and bilingual parentheticals. Only explicit bilingual glosses are
   accepted; do not infer a translation from a parallel sentence.
3. Normalize source, target and domain for comparison: case-fold, collapse
   whitespace, strip wrapping punctuation and full-width spaces. Preserve the
   display form.
4. Deduplicate on normalized source + target + domain. Merge evidence IDs,
   aliases, forbidden variants, definitions, examples and usage boundaries; keep
   the highest-confidence row and record every merged locator.
5. Detect conflicts on normalized source + domain with more than one attested
   target. Keep every attested row, set `status: conflict`, assign a conflict
   group, lower confidence to low, and write one pending entry with all
   candidates. Do not choose a winner.
6. Treat the same source in a different domain as domain-specific, not a
   conflict.
7. A source with no target becomes `status: pending`, reason
   `no_attested_target`; no translation is generated.
8. Attach provenance. Prefer an explicit evidence record linked by term ID or
   term text. Verify its quote against a supplied content file. If no explicit
   record exists, search only supplied content/source cards for a sentence that
   contains the source term (prefer one that also contains the target). Store
   exact quote, locator, source ID, reading scope and match type. A sentence or
   line that cannot be re-found is never marked `quote_verified`.
9. Pair abbreviations only from co-occurrence in a supplied source:
   `full form (ABC)`, `ABC (full form)`, `中文（ABC）`,
   `中文（full form, ABC）` or `full form（中文, ABC）`. Validate the pairing
   by initials/acronym subsequence. Record `abbreviation`, `full_form`, add the
   alternate form to `aliases`, and write a `link_abbreviation` change with its
   own locator and quote.
10. Assign deterministic `T0001` ids after sorting by normalized source, domain
    and target. Assign deterministic evidence IDs; keep supplied evidence IDs.
11. Compute coverage: terms, targets, definitions, boundaries, aliases,
    abbreviations, verified quotes, status, confidence, review status, evidence
    levels, domains and source status.
12. Preserve `output_contract` verbatim, fill recognized keys, set unknown keys
    to `null` and list them in `contract_compliance.unmapped`.

## Thresholds

| Rule | Value |
|---|---|
| Dedup key | normalized source + target + domain |
| Conflict key | normalized source + domain with more than one target |
| Pending reasons | `no_attested_target`, `conflict`, `unread`, `evidence_gap` |
| Evidence levels | A = verified quote with source+target; B = verified quote with term-level/source-only match; C = explicit record supplied but quote not re-found; D = input record only |
| Quote status | `verified_source`, `explicit_record_unverified`, `missing` |
| Abbreviation | linked only from an attested full-form/abbreviation co-occurrence |
| Review status | `ready`, `needs_evidence`, `needs_boundary_or_definition`, `conflict`, `pending` |
| Status partial | any pending term, conflict group, missing definition, missing boundary or missing evidence |
| Source status | `ok`, `unread`, `missing`, `access_failed`; concept mismatch is a term-level reason, not a source status |

## Boundaries

- No source material contains the target term; the Skill will not
  machine-translate or guess.
- The task is general translation of a manuscript; use a faithful translation
  workflow.
- The task is to verify a term against a live database or the web; this Skill is
  offline and reports the access state instead.
- A source card and its `sources.json` record are one source; the card is the
  readable excerpt and the record is metadata. Both are hashed, but the
  literature source count uses the structured source ID once.

## Why these rules

The rules are deliberately conservative. A false positive (removing a meaningful
expression, inventing a translation or a citation) is worse than a false
negative, because the author can always remove more, but cannot recover a
deleted condition or a fabricated source. Every uncertain case is therefore
`flag` / `preserve` / `needs_review` / `pending` / `evidence_level=D`, not an
automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. IDs are assigned from
sorted normalized keys, never from a random seed or wall-clock timestamp.
`run-log.json` records Python/platform execution conditions, tools, input paths,
phases, read scopes, extraction notes, maintenance requests and unfinished items.
