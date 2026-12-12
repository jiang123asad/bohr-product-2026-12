# Annotation index and retriever — Skill package

`challenge-c050aaed`, Bohr Product 2026-12, Library track.

## What it does

Given annotation records (JSON inline or `annotations.json`/`.csv`) and optional
document metadata, the Skill:

1. parses highlights, underlines, margin notes and handwritten marks;
2. keeps page/paragraph/bbox anchors and flags unlocated records;
3. normalises tags through a visible synonym table;
4. groups duplicate document downloads by SHA-256 and merges duplicate
   annotations on the same copy/page/type/text;
5. builds a tag/text/concept/page index;
6. answers retrieval queries with locators and match reasons, or `no_match`.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `annotations[]` or `annotations.json`/`.csv`: id, document_id, page, quote,
  note, tags, type, color, bbox.
- `documents[]`: document_id, path, title, version, sha256.
- `queries[]`: `{id, query, mode}` with modes `tag`, `text`, `concept`, `hybrid`
  and optional filters (`document_id`, `page`, `type`, `tag`).
- Optional `tag_synonyms` and `output_contract`.

## Outputs

`result.json`, `annotations.normalized.json`, `index.json`, `tag-map.csv`,
`dedup.csv`, `retrieval.csv`, `retrieval.md`; `validation.json` after validation.

## Dependencies

Python 3.10+, standard library only. No PDF parser is required because the Skill
consumes an annotation export, not raw PDF objects.

## Limits

- Does not extract annotations from PDFs; requires an export.
- Page anchors are only as reliable as the supplied metadata.
- Tag normalisation is table-driven; unseen synonyms stay separate.
- Concept clusters are co-occurrence, not an ontology or embeddings.
- Retrieval is lexical + tag matching.
- No network, credentials or hidden benchmark score.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Extend `assets/tag-synonyms.json` per project; keep the table in version
  control with the package.
- Run `scripts/selftest.py` after changing grouping, tags or retrieval.

## Synthetic example

`examples/mini_case.json`, `examples/fixtures/papers/` and
`examples/fixtures/annotations.csv` are invented. They are **not** a formal case
answer. See `examples/expected.md`.

Version 1.0.0.
