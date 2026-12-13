# Method — annotation organisation and retrieval

## 1. Parsing

| Canonical field | Aliases |
|---|---|
| `annotation_id` | `annotation_id`, `id`, `aid`, `key` |
| `document_id` | `document_id`, `document`, `doc_id`, `file`, `source`, `paper_id`, `parentItem` |
| `page` | `page`, `page_number`, `pageno`, `p`, `annotationPageLabel`, `pageLabel` |
| `quote` | `quote`, `text`, `highlight`, `selected_text`, `excerpt`, `content`, `annotationText` |
| `note` | `note`, `comment`, `annotation`, `body`, `remark`, `annotationComment` |
| `tags` | `tags`, `tag`, `labels`, `keywords`; strings or `{"tag": ...}` objects |
| `type` | `type`, `annotation_type`, `kind`, `style`, `annotationType` |
| `color` | `color`, `colour`, `highlight_color`, `annotationColor` |

If a document id is supplied as a path, it is matched against declared document
paths. If no document record exists, a stub with `declared: false` is created and
the run becomes `partial`.

Pyzotero/Zotero API items are unwrapped from `data`; the item `key` is retained
and the API object's numeric `version` is not confused with a document version.

`quote_original` and `note_original` preserve input strings character-for-character
after JSON/CSV decoding; normalized `quote`/`note` are used only for matching. `anchor`
preserves page label, zero-based page index, paragraph, character offset, bbox,
parsed `annotationPosition` and `annotationSortIndex`. With no numeric page label,
a supplied `pageIndex` deterministically yields `page = pageIndex + 1` and a
`page_from_index` flag. Otherwise a missing page stays `null`/`unlocated`.

When document text is available, source matching permits only whitespace/case
variation. `evidence.source_excerpt` is the actual source substring. If explicit
page markers exist, the quote is also checked on the supplied page; a mismatch is
flagged without moving the annotation. Without page markers, `matched_document`
does not claim independent page verification. Text files use the normal text
reader; supplied PDFs may use an already-installed `pypdf`. Unsupported or
unreadable binary content stays empty and yields `source_unavailable`, rather than
being decoded as garbage and misreported as a quote mismatch.

## 2. Document identity

1. Compute SHA-256 of the actual file if a path exists; otherwise use the
   declared `sha256`; otherwise hash available text.
2. Documents sharing a SHA-256 are the same physical copy. Sort by path length,
   path, document id; the first is `canonical_copy_id`.
3. Give each version a distinct `document_id` (for example `paper1` and
   `paper1_v2`); different hashes/versions are never title-merged and
   `document_version` is preserved. A repeated id produces a `document_conflicts`
   record containing overridden and kept metadata plus a distinct-id recovery
   instruction; the last declaration is retained and the run is `partial`.
4. Annotation `canonical_document_id` points to the canonical copy, while
   `document_id` and `document_version` keep the original provenance.

This is how a duplicate download (`paper1_copy`) is merged without merging a
revised version (`paper1_v2`).

## 3. Tag normalisation

```
NFKC → lower → strip leading # → spaces/underscores/slashes to -
→ remove other punctuation → collapse - → complete-form synonym lookup
→ singularise trailing s only if no mapping matched → retry lookup → first 12 unique
```

The synonym table is `assets/tag-synonyms.json`; `case.json.tag_synonyms`
replaces it. The table is intentionally small and visible. `tag-map.csv` records
every raw occurrence and whether a synonym or mechanical normalisation was used.

## 4. Type normalisation

| Raw examples | Canonical |
|---|---|
| highlight, 高亮 | `highlight` |
| underline, 划线 | `underline` |
| note, comment, margin note, 批注 | `margin_note` |
| handwritten, 手写, ink | `handwritten` |
| sticky, tag, text | `note` |
| image | `image` |
| anything else | `unknown` |

Type is part of identity: a highlight and a margin note on the same quote are
different reading acts and are not merged.

## 5. Deduplication

Two annotations join a group only if all of:

1. same `canonical_document_id`;
2. same `page` (including both `null`? **No** — unlocated annotations are never
   merged, because there is no page evidence);
3. same `type`;
4. non-empty quote or note (two wholly empty records are never merged);
5. same quote hash (when a quote exists) or note hash (for quote-less notes), or
   text similarity >= 0.97.

Union-find gives transitive groups. Canonical = lowest annotation id. Non-canonical
members get `duplicate_of` = canonical, `dedup_basis`, and `annotation_group`.
They remain in `annotations.normalized.json` and are excluded from the index and
from retrieval hits.

## 6. Index

- `by_tag[tag]` — canonical annotation ids carrying that tag.
- `by_document[doc]` — ids on the canonical copy.
- `by_page["<doc>#p<n>"]` — ids with that page.
- `by_type[type]`.
- `tokens[token]` — ids whose quote/note contains the token.
- `concepts[]` — connected components of tags with Jaccard >= 0.34 on at least
  one annotation; label = most frequent tag; ids = union of member tags' ids;
  `relation_basis` records each qualifying pair, co-occurrence count and Jaccard.

The index covers canonical annotations only. Duplicates are reachable through
`duplicate_groups`.

## 7. Retrieval

### Modes

| Mode | Score |
|---|---|
| `tag` | exact 3.0; partial containment 1.5 |
| `concept` | query normalised through synonyms; matches concept label or cluster tag 2.5 |
| `text` | `(0.8 + 1.8 × coverage) × (1 + 0.15 × matched_terms)` + 1.5 exact multi-term phrase |
| `hybrid` | sum of the applicable components |

`coverage` = query terms present in quote+note / all query terms. Tokens come
from `skillkit.tokenize` (Latin words + CJK bigrams, stopwords removed).

Filters: `document_id` (canonical or original copy id), `page`, `type`, `tag` and
`tags`. Every entry in a `tags` list must be present after normalisation (AND).
Top-k default 10 (case `retrieval_top_k`). Ties by annotation id.

A hit carries `score`, `match_reason` (e.g. `tag:ml`, `text:random,forest`,
`phrase:exact`), the original page/locator, unmodified `quote_original`, full
`anchor`, source `evidence`, and any supplied `source_uri`. A query with no
positive score is `no_match` with a filter-aware reason; it is not filled with
the nearest annotation.

## 8. Query ids

Supplied `id` is preserved (`Q1`). A query without an id gets `Q001`, `Q002`, ...
in input order. Duplicate ids are not expected; the CSV writer keeps the last
occurrence but the result list would show both — the validator flags a duplicate.

## 9. Determinism

Annotation order follows input order. Group ids, concept ids, tag counts, index
keys and hit order are deterministic. Only `change_records[].at` varies. The
self-test compares two runs.

## 10. Public-project design references

Consulted 2026-12-13; these informed data modelling only, without copying code:

1. **Zotero selection model** — https://github.com/zotero/zotero/pull/3341 keeps
   `sortIndex`, `pageLabel`, `position` and `text` together as separate selection
   fields. This package likewise keeps display page, physical position, sort
   order and original evidence separate instead of collapsing them into a page
   number.
2. **Pyzotero API envelope** — https://github.com/urschrei/pyzotero demonstrates
   records accessed as `item['data']` with a stable item `key`. This package
   accepts that envelope (and Zotero tag objects) directly while ensuring the API
   object version is not mistaken for a document revision.
