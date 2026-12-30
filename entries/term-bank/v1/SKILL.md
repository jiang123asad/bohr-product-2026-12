---
name: bilingual-terminology-builder
description: >-
  Build an evidence-grounded Chinese-English terminology database from supplied
  glossaries, tables, JSON records, existing libraries or explicit bilingual
  pairs. Normalize duplicates, flag same-domain conflicts, leave missing targets
  pending, verify quotes and locators against source cards, pair abbreviations
  with attested full forms only, and check fields required by output_contract.
  Use for 中英术语库, 术语表整理, 术语补证, 术语维护, bilingual glossary and
  terminology database tasks. Never machine-translate or invent a citation.
---

# Build an attested Chinese-English terminology database

A Skill for accumulating terminology without guessing. Every target term and
every abbreviation link must be attested in the supplied material. A source term
with no target becomes a pending item; a source term with two attested targets
becomes a flagged conflict; a term whose quote cannot be verified keeps an
explicit evidence gap instead of receiving a fabricated citation.

## When to use

- A case supplies a glossary, glossary table, existing term library, JSON term
  records, source cards, evidence records or explicit source-target pairs.
- The task asks for `terms.json`, `pending.json`, `sources.json`,
  `evidence.json`, `changes.json`, `run-log.json` and `summary.md`, with a
  definition, usage boundary, aliases, evidence IDs and status per term.
- The author needs duplicate merging, conflict handling, abbreviation-full form
  pairing, quote verification or a maintenance record for unresolved terms.

Do not use when:

- No supplied material contains the target term; the Skill will not
  machine-translate or infer a translation from general knowledge.
- The task is general manuscript translation; use a faithful translation Skill.
- The task requires live web retrieval or a paywalled database; this Skill is
  offline and reports `missing` / `unread` / `access_failed` instead.

## Inputs

| Path | Content |
|---|---|
| `input.json` or `case.json` | domain, terms / term records, optional `output_contract` |
| `task.md` | domain scope, required columns, status rules and special requests |
| `sources.json` | literature metadata; one record per source, optional card path |
| `source-cards/` | readable excerpts, frontmatter with `source_id`, `read_scope` |
| `evidence.json` / `existing-evidence.json` | explicit evidence records with quotes and locators |
| `existing-library.json` | old term table to audit or maintain |
| `change-requests.json` | maintenance requests, preserved in `changes.json` and `run-log.json` |

`--input` accepts a JSON file or a directory. A directory resolves `input.json`
first and `case.json` second. A case file at `/input/case.json` remains
supported. Source cards and `sources.json` describe the same material and are
counted once: the card supplies the readable excerpt/hash, the structured record
supplies metadata.

## Outputs

All paths are under `--out` (default `/app/output`).

| File | Purpose |
|---|---|
| `terms.csv` / `terms.json` | normalized bilingual term table |
| `pending.json` | missing targets, conflicts and unresolved evidence |
| `sources.json` | literature metadata plus a separate input-file hash manifest |
| `evidence.json` | term-to-source evidence, locator, verified quote and scope |
| `changes.json` | duplicate merges, conflicts, abbreviation links, evidence gaps, maintenance requests |
| `run-log.json` | execution conditions, phases, tools, read scope and unfinished items |
| `summary.md` | coverage overview, source status and gaps |
| `result.json` | contract-preserving result with stats, coverage, uncertainty and validation |

Every term carries `term_id`, `source_term`, `target_term`, `domain`,
`definition`, `usage_boundary`, `aliases`, `abbreviation`, `full_form`,
`evidence_ids`, `evidence_level`, `source_locator`, `confidence`,
`collection_status` and `review_status`. `status` records workflow state
(`ok` / `conflict` / `pending` / `incomplete_variant`); `collection_status`
records whether the entry was collected; `review_status` records the remaining
review need.

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
python "$SKILL_DIR/scripts/run.py" \
  --input /input/input.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work

python "$SKILL_DIR/scripts/validate.py" \
  --input /input/input.json \
  --result /app/output/result.json \
  --report /app/output/validation.json

python "$SKILL_DIR/scripts/selftest.py"
```

If the mounted file is named `case.json`, pass that path or its directory. If
`task.md` is absent, omit `--task`. `run.py` writes a complete baseline before
any optional agent pass. `validate.py` exits 1 on a structural error and prints
a JSON report. `selftest.py` uses only the synthetic examples in `examples/`.

## Method / rubric

1. Discover the real input file, referenced materials and recursively shipped
   source cards; skip nested sibling case directories and package documentation.
2. Collect term records from nested `terms` / `library` / `glossary` lists,
   dict-of-dicts glossaries, CSV/TSV, Markdown tables, inline pairs and explicit
   bilingual parentheticals. Do not infer a translation from a parallel sentence.
3. Normalize English source, Chinese target and domain for comparison: case-fold,
   collapse whitespace, strip wrapping punctuation and full-width spaces. Keep
   the display form.
4. Merge on normalized source + target + domain. Merge evidence IDs, aliases,
   forbidden variants, definitions, examples and usage boundaries; keep the
   highest-confidence row and record every merged locator.
5. Flag same-domain multiple targets as `conflict`: keep every attested row,
   assign a conflict group and write one pending entry with all candidates. The
   same source in another domain is domain-specific, not a conflict.
6. A source with no target becomes `pending` with `no_attested_target`; no
   translation is generated.
7. Verify provenance. Use explicit evidence records when supplied; otherwise
   search only supplied source cards/content files for a sentence containing the
   source term (preferring one that also contains the target). Store the exact
   quote, line/section locator, source ID and reading scope. Set
   `quote_verified=true` only when the quote is re-found in a supplied file.
8. Pair abbreviations only from co-occurrence: `full form (ABC)` or
   `中文（full form, ABC）` or `中文（ABC）` in a supplied source. Record
   `abbreviation`, `full_form`, put the alternate form in `aliases`, and write a
   `link_abbreviation` change with its own locator. If no pair is attested, leave
   the fields empty.
9. Assign deterministic `T0001` ids after sorting by normalized source, domain
   and target. Assign deterministic evidence IDs; preserve supplied evidence IDs.
10. Compute coverage and gaps: per-status, per-confidence, per-evidence-level,
    per-review-status, per-domain, source status and read scope. Write
    `missing`, `uncertainty`, `run-log.json` and `summary.md`.
11. Preserve `output_contract` verbatim, fill recognized fields, set unknown
    fields to `null`, and list them in `contract_compliance.unmapped`.
    `validate.py` re-reads the contract and the companions; it does not trust
    `result.json` alone.

Thresholds and status rules:

| Rule | Value |
|---|---|
| Dedup key | normalized source + target + domain |
| Conflict key | normalized source + domain with more than one target |
| Pending reasons | `no_attested_target`, `conflict`, `unread`, `evidence_gap` |
| Evidence levels | A = verified quote with source+target; B = verified quote with term-level/source-only match; C = explicit record not re-found; D = input record only |
| Quote status | `verified_source`, `explicit_record_unverified`, `missing` |
| Abbreviation | linked only from an attested `full form (ABC)` / `中文（ABC）` / `中文（full form, ABC）` |
| Review status | `ready`, `needs_evidence`, `needs_boundary_or_definition`, `conflict`, `pending` |
| result status | `partial` when pending, conflicts, missing definition/boundary/evidence remain |

## Failure handling

- No term pair: `status: empty`; write empty artifacts; do not generate general
  knowledge entries.
- A CSV has no recognizable header: read first two non-empty columns only; if
  still unreadable, report it.
- A source has no target: keep the row pending; never call a translation service.
- Two targets in one domain: keep both, flag conflict, add pending entry.
- Missing definition / boundary / evidence: keep the attested pair, mark the
  status field `missing`, lower evidence level, and list the gap; never delete
  or fill it with a guess. When the case ships a source-card/evidence system, a
  term with `evidence_level=D` is also added to `pending.json` as `evidence_gap`.
- A quoted sentence is not found in a supplied card: `quote_verified=false` and
  owner review required; do not call it verified.
- A source card is unread or access failed: record `unread` / `access_failed`
  in `sources.json` and run-log; do not invent its content.
- A maintenance request has no deterministic rule: record it verbatim in
  `changes.json` and `run-log.json` with its status; do not silently apply it.

## Limits

- Offline only: does not search the web, read paywalled papers or verify a term
  against an external standard.
- Does not machine-translate or infer a target from context.
- Cannot resolve a genuine terminological conflict; it presents candidates.
- Inline and abbreviation extraction are conservative and may miss pairs written
  without a delimiter or with a non-standard acronym pattern.
- Exact quote matching tolerates whitespace only; a paraphrase is not verified.

## Minimal examples

`examples/mini_case.json` plus `examples/glossary.md` is the original synthetic
fixture: 13 input rows become 9 terms after 4 duplicate merges, with 1 conflict
group, 1 missing target and 1 missing definition.

`examples/provenance_case/` is a second synthetic fixture (`input.json`,
`task.md`, `sources.json`, `evidence.json`, `source-cards/`). It exercises
`input.json` discovery, source-card deduplication (2 cards + 1 metadata file = 2
sources, not 3), explicit evidence verification, 2 abbreviation links (`HRT`,
`TMP`) and 1 pending term. Both are labelled
`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER` and are not prepared answers.
