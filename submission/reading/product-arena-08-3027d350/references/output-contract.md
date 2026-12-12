# Output contract

`result.json` is UTF-8 JSON. Every list is deterministic for the same input.

## Required top-level fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | from `case.json` (`case_id`, `id`, `caseId`, ...); `unknown-case` if absent |
| `challenge_id` | string | `product-arena-08-3027d350` |
| `status` | `ok \| partial \| empty \| error` | overall outcome |
| `output_contract` | any | verbatim copy of `case.json.output_contract`, or `null` |
| `summary` | string | what was produced and the main limitation |
| `artifacts` | list | `{path, kind, sha256, bytes, note}`; path relative to `/app/output` |
| `evidence` | list | `{claim, source, locator, quote, kind}` |
| `uncertainty` | list of strings | disclosed limits |
| `missing` | list of strings | fields or material that were absent |
| `sources` | list | `{path, sha256, status, bytes, note}` |
| `change_records` | list | `{at, action, version}` UTC timestamps |
| `validation` | object | written by `validate.py`; `ok` is `null` before validation |
| `contract_compliance` | object | `preserved`, `mapped`, `unmapped`, `null_keys` |

## Document fields (`documents[]`, also top-level when one document)

| Field | Type | Invariant |
|---|---|---|
| `document_id` | string | `doc-01`, `doc-02`, ... unique |
| `file` | string | absolute input path, or the provided-text locator |
| `sha256` | string | hash of the file; hash of the text for virtual input |
| `backend` | string | `pymupdf \| pypdf \| pdftotext \| text_file \| provided_text \| provided_text_fallback` |
| `page_count` | int | >= 1; `pages` are numbered `1..page_count` |
| `pages[]` | list | `{number, width, height, chars, text_layer}` |
| `title` | string or null | from PDF metadata or the title block; never invented |
| `authors` | list | from metadata or the first-page author line; `[]` if unknown |
| `abstract` | string or null | only from an Abstract section |
| `sections[]` | list | `{id, title, level, page, bbox, paragraph_ids, char_count}` |
| `paragraphs[]` | list | see below |
| `captions[]` | list | `{id, kind, label, number, text, page, bbox, section, caption_of}` |
| `tables[]` | list | `{id, rows, header, n_rows, n_cols, bbox, page, caption_id, structure_method, structure_confidence, empty_cells}` |
| `equations[]` | list | `{id, number, text, linear_text, latex, latex_source, page, bbox, section, confidence}` |
| `figures[]` | list | `{id, page, bbox, kind, caption_id, caption, label}` |
| `references[]` | list | `{index, text, page, bbox, doi, year}` |
| `footnotes[]` | list | `{id, page, bbox, text, section}` |
| `page_furniture[]` | list | `{text, page, bbox, position, reason}` |
| `parse_confidence` | object | see below |
| `page_offsets` | object | page -> paragraph id -> `[start, end]` in that page's `text` |

## Paragraph fields

| Field | Invariant |
|---|---|
| `id` | unique within the document, `p0001`... |
| `text` | non-empty, verbatim from the PDF text layer |
| `page` | 1-based page number |
| `bbox` | `[x0,y0,x1,y1]` in PDF points, or `null` for text-only input |
| `section` | nearest heading title, or `null` for front matter |
| `section_id` | existing section id, or `null` |
| `section_path` | list of ancestor heading titles |
| `char_span` | `[start, end]` with `0 <= start <= end`; page-relative |
| `line_count` | number of source lines |
| `source` | `pdf_text`, `text_file` or `provided_text` |

## `parse_confidence`

```json
{
  "score": 0.0,
  "components": {"text_layer": 0.0, "bbox_anchor_coverage": 0.0, "structure": 0.0,
                 "reading_order": 0.0, "character_cleanliness": 0.0},
  "issues": ["..."],
  "method": "heuristic_v1",
  "not_measured": ["true reading-order accuracy", "table cell accuracy", "OCR accuracy"],
  "per_page": [{"page": 1, "chars": 0, "text_layer": "text"}]
}
```

## Invariants checked by `validate.py`

1. Required keys exist and `status` is in the vocabulary.
2. `case_id` equals the input case id; `output_contract` is byte-equivalent to
   the input contract.
3. Every artifact exists and its SHA-256 matches.
4. Every non-missing source exists and its SHA-256 matches.
5. Pages are exactly `1..page_count`; paragraph/table/equation/caption pages are
   in range.
6. Paragraph ids are unique across documents; `char_span` is ordered; text is
   non-empty.
7. Bbox is present for PyMuPDF paragraphs; it may be `null` for text backends.
8. `caption_of` points to an existing figure or table, or is `null`.
9. Table rows are rectangular; `n_rows`/`n_cols` match the rows.
10. Counts (`documents`, `pages`, `sections`, `paragraphs`, `captions`,
    `tables`, `equations`, `figures`, `references`) match the arrays.
11. `status: ok` implies at least one page and one paragraph.

## Contract aliases

`CONTRACT_ALIASES` in `run.py` maps contract keys to result fields:
`sections`, `paragraphs`, `tables`, `equations`, `figures`, `references`,
`captions`, `title`, `authors`, `abstract`, `page_anchors`,
`parse_confidence`/`confidence`, `full_text`/`document`, `pages`, `footnotes`.

Unrecognized keys are set to `null` and listed in
`contract_compliance.unmapped`; they are not silently dropped.

## Evidence rules

- Every section heading produces one evidence item with page/bbox and the
  heading text as `quote`.
- Every caption produces one item with its verbatim text.
- Table items quote the header row.
- Quoted text is a substring of the parsed source after whitespace
  normalization. No evidence item is synthesized.
