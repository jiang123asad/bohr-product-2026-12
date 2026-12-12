---
name: annotation-index-retriever
description: Parse reading annotations (highlights, underlines, margin notes, handwritten marks) with page anchors, normalise free-text tags through a documented synonym table, merge duplicate annotations from duplicate downloads without merging different pages, build a queryable tag/text/concept index, and retrieve by tag, text, concept or page. Use for PDF/Zotero-style annotation cleanup, reading-note consolidation and evidence retrieval. Triggers include 阅读批注, 高亮整理, 标签归一, 批注去重, 页码锚点, 笔记检索, annotation cleanup, tag normalisation, highlight deduplication, note retrieval, annotation index.
---

# Annotation organisation and retrieval

Turns an annotation export into a clean, queryable index. Every annotation keeps
its page anchor and document version. Duplicate highlights from duplicate
downloads are merged by content, not by filename; different pages are never
merged. Tags are normalised through a visible synonym table.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies annotation records and asks to:

- normalise messy tags (`ML`, `machine learning`, `机器学习`) into a controlled set;
- merge duplicate highlights/notes from duplicate downloads or repeated exports;
- keep `page`, `paragraph`, `bbox` anchors while consolidating;
- build a searchable index by tag, text, concept or page;
- retrieve the reading evidence behind a concept, with locators;
- audit annotations that lost their page anchor.

Do not use for: extracting annotations from a PDF binary without an export,
reading the paper's scientific content, literature search, or writing a review.
This Skill works on supplied annotation records (JSON/CSV) and supplied document
metadata.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `case_id`, `annotations[]` or an annotation export file, optional `documents[]`, `queries[]`, `tag_synonyms`, `output_contract` |
| `/input/task.md` | no | instructions |
| `/input/annotations.json` / `.csv` | optional | used when `case.json` has no inline `annotations` list |
| files under `/input/**` | optional | document files used for content hashes/titles |

Annotation fields (aliases supported): `id`, `document_id`/`document`/`file`,
`page`, `quote`/`text`/`highlight`, `note`/`comment`, `tags`, `type`/`kind`,
`color`, `bbox`, `paragraph`, `char_start`, `created_at`, `author`.
Document fields: `document_id`, `path`, `title`, `version`, `sha256`.

Missing page → `page: null`, `anchor_status: "unlocated"`, flag `page_missing`.
It is reported, not guessed from the quote.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | annotations, documents, duplicate groups, index summary, query results, counts, uncertainty, contract echo |
| `annotations.normalized.json` | every annotation with normalised tags, type, page anchor and locator |
| `index.json` | `by_tag`, `by_document`, `by_page`, `by_type`, `tokens`, `concepts` |
| `tag-map.csv` | every raw tag occurrence → normalised tag |
| `dedup.csv` | duplicate annotation groups |
| `retrieval.csv` | one row per hit (or one `no_match` row per query) |
| `retrieval.md` | human-readable query results |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Build the normalised annotation store and index

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

This reads inline annotations or `annotations.json`/`.csv`, normalises tags and
types, groups duplicate document copies by SHA-256, merges duplicate annotations,
builds the index, runs the supplied queries, and writes all artifacts.

### 2. Review the merge and no-match queue

Read `/app/output/retrieval.md` and `result.json`:

- `duplicate_groups`: confirm that members share document copy, page, type and
  text;
- `page_missing`: annotations that cannot be anchored;
- `queries[].no_match`: retrieval gaps, with `no_match_reason`;
- `tag_map`: raw → normalised mapping.

There is no semantic override pass: retrieval is deterministic and every hit
carries its match reason. If a synonym is wrong, edit `assets/tag-synonyms.json`
or supply `case.json.tag_synonyms` and rerun.

### 3. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator re-reads the input annotations, checks coverage, page-locator
consistency, tag normalisation, duplicate semantics, index consistency, query
coverage and hit anchors.

### 4. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

Covers inline JSON and CSV annotation inputs.

## Method and rubric

### Document copies and versions

- Documents are keyed by `document_id`. A SHA-256 over the actual file (or
  supplied hash) identifies byte-identical copies.
- Documents with the same SHA-256 are one physical copy; the shortest path/id is
  canonical. An annotation on `paper1_copy` is re-anchored to `paper1`.
- Documents with the same `document_id` but different version/hash remain
  separate anchors. An annotation on v2 is **not** merged with a similar v1
  annotation unless page, type and text are identical.
- The original `document_id` and `document_version` are preserved even when
  `canonical_document_id` points to a copy.

### Tag normalisation

1. NFKC, lower-case, trim, strip leading `#`.
2. Spaces, underscores and slashes → hyphen.
3. Remove characters outside `[0-9a-z\u4e00-\u9fff-]`; collapse hyphens.
4. Singularise a trailing `s` (not `ss`) for Latin tags.
5. Look up the result in `assets/tag-synonyms.json`; then try the space form.
6. Empty tags are dropped; at most 12 tags per annotation; duplicates removed in
   order.

Every raw tag occurrence is kept in `tag-map.csv` with its normalised value. The
table is a proposal, not applied to the source export.

### Annotation types

`highlight`, `underline`, `margin_note`, `handwritten`, `note`, `unknown`.
Synonyms include Chinese labels (`高亮`, `划线`, `批注`, `手写`). An unknown type
becomes `unknown`; it is not silently treated as a highlight.

### Duplicate rule

Two annotations merge only when they share:

- the same canonical document copy;
- the same page;
- the same type;
- the same quote hash (or, for quote-less notes, the same note hash), or text
  similarity >= 0.97.

A highlight and a margin note on the same quote are **not** duplicates: they
carry different reading intent. Annotations on different pages never merge.
Group id `AG###`; canonical is the lowest annotation id; every other member keeps
its id and gets `duplicate_of`.

### Index

| Index | Key | Value |
|---|---|---|
| `by_tag` | normalised tag | sorted canonical annotation ids |
| `by_document` | canonical document id | ids |
| `by_page` | `<doc>#p<page>` | ids |
| `by_type` | type | ids |
| `tokens` | token | ids |
| `concepts` | `C###` | tags + ids |

Concept clusters are connected components of tags that co-occur on at least one
annotation with Jaccard >= 0.34. The label is the most frequent tag. This is a
transparent co-occurrence aid, not an ontology.

### Retrieval modes

- `tag`: exact normalised tag match (score 3) or partial containment (1.5).
- `text`: token overlap over quote + note; score `(0.8 + 1.8 × coverage) ×
  (1 + 0.15 × matched_terms)`.
- `concept`: query normalised through the synonym table; matches the concept
  label or any tag in the cluster (score 2.5).
- `hybrid` (default): tag + concept + text.
- Filters: `document_id`, `page`, `type`, `tag`.
- Top-k default 10. A query with no positive score is `no_match`, with a reason;
  no fabricated hit.

Only canonical annotations are returned; duplicates remain in the store and are
linked, not lost.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No annotations | `status: empty`, no fabricated rows |
| Annotation document not declared | document stub with `declared: false`; status `partial`; uncertainty |
| Page missing | `page: null`, `unlocated`, `page_missing`; status `partial` |
| Page string `p. 12` | parsed to 12; the original `anchor` is preserved |
| Empty quote and empty note | kept, flagged `empty_content`; not indexed by text |
| Duplicate annotation id | suffix `#2`, both retained |
| Query with no hit | `no_match`, reason, no invented evidence |
| Tag outside the synonym table | normalised mechanically and kept; not forced into a known concept |
| Annotation on a duplicate download | re-anchored to canonical copy and merged by content |
| Annotation on a different version | kept separate; version preserved |
| Contract unknown key | null placeholder + `unmapped` |

## Limits

- Works on an annotation export, not on raw PDF annotation objects; no PDF
  coordinate extraction.
- Page anchors are only as good as the supplied `page`/`bbox`/`paragraph`; a
  missing anchor is flagged, never reconstructed from text.
- Tag normalisation is table-driven; a tag absent from the table is only
  mechanically normalised.
- Concept clusters are co-occurrence, not semantic embeddings.
- Retrieval is lexical + exact tag matching; synonyms beyond the table are not
  discovered.
- No network, credentials, or hidden benchmark score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json` has 10 annotations on three document records (paper1,
its duplicate download, and a revised v2), plus five queries. Expected:

- `A001` and `A002` (duplicate download, same page/quote/type) merge into `AG001`;
- `A006`/`A007` (identical margin notes) merge into `AG002`;
- `A001` tags become `soil-carbon`, `machine-learning`;
- `A008` has no page and is flagged, not placed on page 1;
- `A009` stays anchored to `paper1_v2`, not merged with `A001`;
- Q1 tag `ML` → A001, A003; Q2 text `random forest` → A003, A004;
  Q3 concept `machine learning` → A001, A003; Q4 unknown tag → `no_match`;
  Q5 page-4 filter → A005, A006.

See `examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py
scripts/validate.py
scripts/selftest.py
scripts/skillkit.py
assets/tag-synonyms.json
references/method.md
references/output-contract.md
references/failure-modes.md
examples/mini_case.json
examples/fixtures/papers/
examples/fixtures/annotations.csv
examples/expected.md
```

Version 1.0.0. Python 3.10+; standard library only.
