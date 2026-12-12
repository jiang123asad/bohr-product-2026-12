---
name: bilingual-terminology-builder
description: >-
  Extract Chinese-English term pairs from supplied glossaries, tables, JSON records or explicit pairs, merge duplicates, flag same-domain conflicts, mark missing targets as pending, and preserve a source locator and evidence quote for every term. Use when a case asks for a bilingual terminology table, glossary consolidation, term verification or a database that must not invent translations. Triggers include 中英术语库, 术语表, bilingual glossary, terminology database, term extraction, 术语冲突, 待核实译法.
---

# Build an attested Chinese-English terminology database

A Skill for accumulating terminology without guessing. Every target term must be attested in the supplied material; a source term with no target becomes a pending item, and a source term with two attested targets becomes a flagged conflict rather than a silent choice.

## When to use

- A case supplies a glossary, a bilingual table, term records or explicit source-target pairs.
- The task asks for a CSV/JSON terminology database with definitions, examples, forbidden variants, confidence and source locators.
- The author needs duplicate merging, conflict handling or a pending list for terms that cannot be verified from the supplied material.

Do not use when:

- No source material contains the target term; the Skill will not machine-translate or guess.
- The task is general translation of a manuscript; use a faithful translation workflow.
- The task is to verify a term against a live database or the web; this Skill is offline.

## Inputs

| Path | Content |
|---|---|
| `/input/case.json` | terms/term_pairs/glossary list, domain, language direction, optional output_contract |
| `/input/task.md` | domain, required columns, confidence rules and scope |
| `/input/materials/` | CSV, TSV, Markdown tables, JSON term records, txt or docx glossaries |

The schema varies. The script reads common aliases and nested keys, and never
invents a missing field. If `/input/task.md` conflicts with `case.json`, the
task file wins for scope and the case wins for facts; the conflict is recorded.

## Outputs

| File | Purpose |
|---|---|
| `terms.csv` | the bilingual term table |
| `terms.json` | the same rows in machine-readable form |
| `pending.json` | terms with no attested target and same-domain conflicts with candidates |
| `sources.json` | input files, sizes and SHA-256 |
| `evidence.json` | term-to-source locator and quote |
| `changes.json` | duplicate merges and conflict flags |
| `run-log.json` | phase counts for reproducibility |
| `summary.md` | database overview and counts |
| `result.json` | contract-preserving result with stats and uncertainty |

All paths are under `/app/output`. `result.json` always contains `case_id`,
`challenge_id`, `status`, `output_contract`, `summary`, `artifacts`, `evidence`,
`uncertainty`, `missing`, `sources`, `change_records` and `validation`.

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
python "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work

python "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json

python "$SKILL_DIR/scripts/selftest.py"
```

`run.py` writes a complete baseline before any optional agent pass. If time is
short, the baseline is still a usable deliverable. `validate.py` exits 1 on a
structural error and prints a JSON report. `selftest.py` uses only the synthetic
example in `examples/`.

## Method / rubric

1. Collect explicit term records first, then parse CSV/TSV headers, Markdown tables, JSON term lists and explicit inline pairs. Only explicit pairs are accepted; do not infer a translation from a parallel sentence.
2. Normalize source, target and domain for comparison: case-fold, collapse whitespace, strip wrapping punctuation and full-width spaces. Preserve the display form in the output.
3. Deduplicate on normalized source + target + domain. Merge evidence ids, forbidden variants, definitions and examples; keep the highest-confidence row and record how many rows were merged.
4. Detect conflicts on normalized source + domain with more than one attested target. Keep every attested row, set `status: conflict`, assign a conflict group, lower confidence to low, and write one pending entry with all candidates. Do not choose a winner.
5. Treat the same source term in a different domain as domain-specific, not a conflict.
6. A source term with no target becomes `status: pending`, reason `no_attested_target`; no translation is generated.
7. Attach a source locator and evidence quote to every term. Mark a missing definition as `definition_status: missing` and list it in `missing`.
8. Assign deterministic `T0001` ids after sorting by normalized source, domain and target.

Thresholds and status rules:

| Rule | Value |
|---|---|
| Dedup key | normalized source + target + domain |
| Conflict key | normalized source + domain with more than one target |
| Pending reasons | no_attested_target | conflict | unread |
| Confidence | high for an explicit table row with definition, medium for a pair-only or inline row, low for a conflict or unverified row |
| Status partial | any pending term, conflict group or missing definition |

## Failure handling

- No term pair: `status: empty`; do not generate a glossary from general knowledge.
- A CSV has no recognizable header: treat the first two columns as source and target only if they are non-empty; otherwise report the file as unreadable.
- A source term appears with two targets in one domain: keep both, flag a conflict, and add a pending entry.
- A target is missing: keep the source row, mark it pending, and never call a machine-translation service.
- A definition is missing: keep the attested pair, mark `definition_status: missing`, and list it in `missing`.

## Limits

- Does not search the web, read paywalled papers or verify a term against an external standard.
- Does not machine-translate or infer a target from context.
- Cannot resolve a genuine terminological conflict; it presents the candidates for an author or domain expert.
- Inline extraction is conservative and may miss pairs written in free prose without a delimiter.

## Minimal example

`examples/mini_case.json` and `examples/glossary.md` are synthetic and contain ten explicit rows plus three glossary rows. The expected database has nine term rows, four merged duplicates, one conflict group for `membrane fouling` (膜污染 vs 膜结垢), one missing target (`alginate`) and one missing definition (`concentration polarization`).

The example is labelled `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`. It is a
test fixture, not a prepared answer for any fixed case.
