# Research material classifier, namer and deduplicator — Skill package

`challenge-666fefb0`, Bohr Product 2026-12, Library track.

## What it does

Given `/input/case.json` (and optional actual files), the Skill:

1. resolves a documented type/topic/status taxonomy (default + case override);
2. classifies every record with explicit evidence and a topic confidence;
3. builds a deterministic filename from year, first author, short title and an
   optional template, with fallbacks for missing fields;
4. groups duplicates/versions by SHA-256, DOI/arXiv/PMID and conservative
   title/author/year matching;
5. selects a canonical record and assigns version roles;
6. writes a complete rename map and duplicate table without touching originals.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `records` / `papers` / `files` / `items` list with `id`, `path`, `title`,
  `authors`, `year`, `doi`, `arxiv_id`, `pmid`, `venue`, `type`, `status`,
  `abstract`, `keywords`, `sha256`.
- Optional `topics` or `taxonomy` override; optional `naming.template`.
- Optional actual files: a missing title/abstract can be filled from the real
  document; nothing is fetched from the web.

## Outputs

`result.json`, `classification.csv`, `rename_map.csv`, `duplicates.csv`,
`taxonomy.json`, `review.md`; `validation.json` after validation.

## Dependencies

Python 3.10+, standard library. `pypdf` optional for PDF text; without it the
record is classified from supplied metadata and the extraction warning is kept.

## Limits

- Rule-based; no live DOI/PubMed lookup or retraction check.
- Topic matching is lexical; unseen synonyms → `unclassified`.
- Conservative dedup may leave a true duplicate unmerged.
- The rename map is a plan, not an applied filesystem operation.
- Missing metadata stays null; `unknown`/`unclassified` are honest outcomes.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failure behaviour: `references/failure-modes.md`.
- Taxonomy: `assets/taxonomy.json`.
- Run `scripts/selftest.py` after changing thresholds, names or the taxonomy.

## Synthetic example

`examples/mini_case.json` and `examples/fixtures/files/` are invented. They are
**not** a formal case answer. See `examples/expected.md`.

Version 1.0.0. No credentials, no network.
