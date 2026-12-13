# Annotation index and retriever — Skill package

`challenge-c050aaed`, Bohr Product 2026-12, Library track.

## What it does

Given annotation records (JSON inline or `annotations.json`/`.csv`) and optional
document metadata, the Skill:

1. parses plain JSON/CSV and Zotero/Pyzotero API annotation items;
2. keeps page label/index/position/sort-order anchors and verbatim quote/comment text;
3. records the actual matched source excerpt when document text is available;
4. normalises string or object tags through a visible synonym table;
5. groups duplicate document downloads by SHA-256 and conservatively merges
   annotations on the same copy/non-null-page/type/text; repeated document ids
   produce explicit `document_conflicts` rather than silent overwrites;
6. builds a tag/text/concept/page index;
7. answers retrieval queries with locators, original evidence and match reasons,
   or `no_match`; supports exact-phrase ranking and AND tag filters.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `annotations[]` or `annotations.json`/`.csv`: id/key, document_id/parentItem,
  page/annotationPageLabel, quote/annotationText, note/annotationComment,
  tags (strings or `{"tag": ...}`), type/annotationType, color, bbox,
  annotationPosition and annotationSortIndex. Pyzotero `data` wrappers are read.
- `documents[]`: document_id, path, title, version, sha256.
- `queries[]`: `{id, query, mode}` with modes `tag`, `text`, `concept`, `hybrid`
  and optional filters (`document_id`, `page`, `type`, `tag`, `tags`). Multiple
  `tags` use AND. An omitted id is assigned deterministically (`Q001`, ...).
- Optional `tag_synonyms` and `output_contract`.

## Outputs

`result.json`, `annotations.normalized.json`, `index.json`, `tag-map.csv`,
`dedup.csv`, `retrieval.csv`, `retrieval.md`; `validation.json` after validation.

## Dependencies

Python 3.10+, standard library for JSON/CSV. No PDF parser is required because the
Skill consumes an annotation export, not raw PDF annotation objects. If `pypdf` is
already installed, supplied PDF text can also be used for source verification;
otherwise the evidence is honestly `source_unavailable`.

## Limits

- Does not extract annotations from PDFs; requires an export.
- Page anchors are only as reliable as the supplied metadata; `pageIndex` is used
  only as an explicit zero-based fallback and the display label is retained.
- Source matching allows case/whitespace differences only; mismatches are flagged.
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

Version 1.1.0.
