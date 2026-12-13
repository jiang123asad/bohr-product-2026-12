# Output contract — annotations

## `result.json`

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from `case.json` |
| `challenge_id` | string | `challenge-c050aaed` |
| `status` | enum | `ok`, `partial`, `empty`, `error` |
| `output_contract` | any | verbatim copy |
| `annotations` | array | every input annotation, exactly once |
| `documents` | array | declared and stub documents |
| `document_conflicts` | array | repeated-id overridden/kept metadata and recovery instruction |
| `duplicate_groups` | array | `AG###` groups |
| `index` | object | by_tag/by_document/by_page/by_type/concepts/tag_counts/token_count |
| `queries` | array | query results with hits |
| `tag_map` | array | raw → normalised tag rows |
| `counts` | object | annotations, unique_annotations, duplicate_groups, duplicate_annotations, documents, document_conflicts, tags, concepts, queries, queries_with_hits, no_match, page_missing, unknown_documents, evidence_matched, evidence_issues, empty_content |
| `missing` | array | `page:<id>` entries |
| `evidence` | array | run-level claims with artifact locators |
| `uncertainty` | array | missing anchors, unknown docs, no-match queries |
| `sources` | array | input files with SHA-256 |
| `change_records` | array | run actions |
| `validation` | object | rewritten by `validate.py` |
| `contract_compliance` | object | mapped/unmapped keys |

## Annotation object

```json
{
  "annotation_id": "A001",
  "document_id": "paper1",
  "canonical_document_id": "paper1",
  "document_version": 1,
  "document_title": "...",
  "page": 2,
  "page_label": "2",
  "page_basis": "page_label",
  "anchor": {"page": 2, "page_label": "2", "page_index": 1,
             "paragraph": null, "char_start": null, "bbox": null,
             "position": {"pageIndex": 1, "rects": [[0, 0, 10, 10]]},
             "sort_index": "00001|000000|00000"},
  "anchor_status": "page",
  "quote": "...",
  "quote_original": "...",
  "note": "...",
  "note_original": "...",
  "evidence": {"status": "matched_document", "supplied_quote": "...",
               "source_excerpt": "...", "source_path": "papers/paper1.md",
               "source_sha256": "64 hex or null", "page_check": "not_available"},
  "source_uri": "zotero://... or null",
  "tags": ["soil-carbon", "machine-learning"],
  "tags_raw": ["Soil Carbon", "ML"],
  "type": "highlight",
  "type_raw": "highlight",
  "color": "yellow",
  "locator": "paper1#p2/aA001",
  "quote_sha256": "64 hex or null",
  "flags": [],
  "annotation_group": "AG001",
  "duplicate_of": null,
  "dedup_basis": "canonical"
}
```

Unlocated annotations have `page: null`, `locator: "<doc>#p?/a<id>"`,
`anchor_status: "unlocated"`, `flags: ["page_missing"]`.

## Duplicate group

```json
{
  "annotation_group": "AG001",
  "canonical_id": "A001",
  "member_ids": ["A001", "A002"],
  "basis": ["exact"],
  "reason": "same document copy, page, type and text (or >= 0.97 similarity)"
}
```

Invariants:

1. `canonical_id ∈ member_ids`; group size >= 2.
2. All members share canonical document, non-null page and type; text is exact or
   connected by explicit near-text similarity edges. Empty-content records never merge.
3. A member belongs to at most one group.
4. Non-canonical `duplicate_of == canonical_id`.
5. Duplicates keep their original page and locator; merging never changes an
   anchor.

## Index object

```json
{
  "by_tag": {"soil-carbon": ["A001", "A005"]},
  "by_document": {"paper1": ["A001", "A003"]},
  "by_page": {"paper1#p2": ["A001"]},
  "by_type": {"highlight": ["A001"]},
  "tokens": {"respiration": ["A001"]},
  "concepts": [
    {"concept_id": "C001", "label": "machine-learning",
     "tags": ["machine-learning", "methods"], "annotation_ids": ["A001", "A003"],
     "relation_basis": [{"tags": ["machine-learning", "methods"],
                         "cooccurrence": 1, "jaccard": 0.5}],
     "reason": "connected component of tag pairs ..."}
  ],
  "tag_counts": {"soil-carbon": 3},
  "token_count": 42
}
```

`by_document` covers every canonical annotation exactly once. Tags and concept
ids in the index must resolve to real annotations.

## Query object

```json
{
  "query_id": "Q1",
  "query": "ML",
  "mode": "tag",
  "filters": {},
  "required_tags": [],
  "query_terms": ["ml"],
  "matched_terms": ["ml"],
  "hits": [
    {"annotation_id": "A001", "document_id": "paper1",
     "canonical_document_id": "paper1", "document_version": 1,
     "page": 2, "locator": "paper1#p2/aA001",
     "quote": "...", "quote_original": "...", "note": "...",
     "note_original": "...", "anchor": {"page": 2},
     "evidence": {"status": "matched_document", "source_excerpt": "..."},
     "source_uri": null, "tags": ["soil-carbon", "machine-learning"],
     "type": "highlight", "score": 3.0, "match_reason": ["tag:machine-learning"]}
  ],
  "hit_count": 1,
  "no_match": false,
  "no_match_reason": null
}
```

A no-match query has `hits: []`, `hit_count: 0`, `no_match: true`, and a
non-empty reason. It still appears in `retrieval.csv` as a single row with
`annotation_id` empty.

## Artifacts

| File | Kind |
|---|---|
| `annotations.normalized.json` | annotations |
| `index.json` | index |
| `tag-map.csv` | tag-map |
| `dedup.csv` | dedup |
| `retrieval.csv` | retrieval |
| `retrieval.md` | report |

Each is listed in `artifacts[]` with a SHA-256. All six are emitted even for
`status: empty`; indexes/tables remain empty and supplied queries are represented
by explicit `no_match` rows.

## Contract echo

Known aliases: `annotations → annotations`, `tag_map → tag_map`,
`duplicate_groups → duplicate_groups`, `retrieval → queries`, `index → index`.
Unknown keys get `null` + `unmapped`; the contract object is never edited.
