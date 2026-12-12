# Method — annotation organisation and retrieval

## 1. Parsing

| Canonical field | Aliases |
|---|---|
| `annotation_id` | `annotation_id`, `id`, `aid` |
| `document_id` | `document_id`, `document`, `doc_id`, `file`, `source`, `paper_id` |
| `page` | `page`, `page_number`, `pageno`, `p` (digits extracted) |
| `quote` | `quote`, `text`, `highlight`, `selected_text`, `excerpt`, `content` |
| `note` | `note`, `comment`, `annotation`, `body`, `remark` |
| `tags` | `tags`, `tag`, `labels`, `keywords` |
| `type` | `type`, `annotation_type`, `kind`, `style` |
| `color` | `color`, `colour`, `highlight_color` |

If a document id is supplied as a path, it is matched against declared document
paths. If no document record exists, a stub with `declared: false` is created and
the run becomes `partial`.

`anchor` preserves `page`, `paragraph`, `char_start`, `bbox` exactly as supplied.
`anchor_status` is `page` or `unlocated`; a missing page is never replaced by 1.

## 2. Document identity

1. Compute SHA-256 of the actual file if a path exists; otherwise use the
   declared `sha256`; otherwise hash available text.
2. Documents sharing a SHA-256 are the same physical copy. Sort by path length,
   path, document id; the first is `canonical_copy_id`.
3. Documents with the same `document_id` but a different hash/version remain
   distinct anchors. `document_version` is preserved.
4. Annotation `canonical_document_id` points to the canonical copy, while
   `document_id` and `document_version` keep the original provenance.

This is how a duplicate download (`paper1_copy`) is merged without merging a
revised version (`paper1_v2`).

## 3. Tag normalisation

```
NFKC → lower → strip leading # → spaces/underscores/slashes to -
→ remove other punctuation → collapse - → singularise trailing s
→ synonym lookup (hyphen form, then space form) → keep first 12 unique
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
| handwritten, 手写 | `handwritten` |
| sticky, tag | `note` |
| anything else | `unknown` |

Type is part of identity: a highlight and a margin note on the same quote are
different reading acts and are not merged.

## 5. Deduplication

Two annotations join a group only if all of:

1. same `canonical_document_id`;
2. same `page` (including both `null`? **No** — unlocated annotations are never
   merged, because there is no page evidence);
3. same `type`;
4. same quote hash (when a quote exists) or note hash (for quote-less notes), or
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
  one annotation; label = most frequent tag; ids = union of member tags' ids.

The index covers canonical annotations only. Duplicates are reachable through
`duplicate_groups`.

## 7. Retrieval

### Modes

| Mode | Score |
|---|---|
| `tag` | exact 3.0; partial containment 1.5 |
| `concept` | query normalised through synonyms; matches concept label or cluster tag 2.5 |
| `text` | `(0.8 + 1.8 × coverage) × (1 + 0.15 × matched_terms)` |
| `hybrid` | sum of the applicable components |

`coverage` = query terms present in quote+note / all query terms. Tokens come
from `skillkit.tokenize` (Latin words + CJK bigrams, stopwords removed).

Filters: `document_id`, `page`, `type`, `tag`. Top-k default 10 (case
`retrieval_top_k`). Ties by annotation id.

A hit carries `score`, `match_reason` (e.g. `tag:ml`, `text:random,forest`) and
the annotation's real page and locator. A query with no positive score is
`no_match` with a reason; it is not filled with the nearest annotation.

## 8. Query ids

Supplied `id` is preserved (`Q1`). A query without an id gets `Q001`, `Q002`, ...
in input order. Duplicate ids are not expected; the CSV writer keeps the last
occurrence but the result list would show both — the validator flags a duplicate.

## 9. Determinism

Annotation order follows input order. Group ids, concept ids, tag counts, index
keys and hit order are deterministic. Only `change_records[].at` varies. The
self-test compares two runs.
