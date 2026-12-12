# Output contract

`result.json` is UTF-8 JSON. Document order follows the workorder; matrix field
order follows the workorder plus appended defaults.

## Required top-level fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | workorder/case id |
| `challenge_id` | string | `challenge-95061011` |
| `status` | `ok \| partial \| empty \| error` | overall outcome |
| `output_contract` | any | verbatim workorder contract or `null` |
| `summary` | string | documents, comparable pairs, conflicts, limits |
| `artifacts` | list | `{path, kind, sha256, bytes, note}` |
| `evidence` | list | `{claim, source, locator, quote, kind}` |
| `uncertainty` | list | disclosed limits |
| `missing` | list | absent documents/pooling/core cells |
| `sources` | list | `{path, sha256, status, bytes, note}` |
| `change_records` | list | `{at, action, version}` |
| `validation` | object | validator report |
| `contract_compliance` | object | preserved/mapped/unmapped/null_keys |

## Comparison fields

| Field | Type | Invariant |
|---|---|---|
| `documents` | list | one object per supplied document |
| `document_count` | int | equals `len(documents)` |
| `fields` | list | includes the 13 defaults |
| `matrix` | object | `field -> document_id -> cell` |
| `comparability` | object | `dimensions`, `pairs`, `comparable_groups`, `pooling`, `pooling_reason` |
| `agreements` | list | per metric: state + documents |
| `conflicts` | list | subset of agreements with `state: conflict` |
| `synthesis_inferences` | list | every item `inference: true` and has `based_on` |
| `source_findings` | list | every item has quote/document/paragraph |
| `coverage` | object | counts and selection limit |
| `counts` | object | documents/fields/cells/reported/conflicts/inferences/overrides |
| `overrides_accepted` / `overrides_rejected` | list | provenance of agent cells |

## Document object

```json
{"source_document_id": "D1", "title": "...", "authors": ["..."], "year": 2024,
 "doi": "10.1000/x", "path": "/input/d1.pdf", "full_text": true,
 "metadata_source": "workorder_object",
 "paragraphs": [{"paragraph_id": "P001", "text": "...", "page": 1,
                  "bbox": [72, 80, 500, 120], "section": null}],
 "text": "..."}
```

`paragraph_id` is unique within the document. `page` may be `null` for inline
JSON without page metadata. `bbox` is PDF points or `null`.

## Matrix cell

```json
{"value": "removal efficiency", "unit": "%",
 "quote": "Removal efficiency increased from 60% to 85% (p = 0.02).",
 "source_document_id": "D1", "paragraph_id": "P002", "page": 2,
 "bbox": null, "char_span": [0, 48], "status": "reported",
 "confidence": 0.72, "method": "keyword_sentence_match"}
```

- `value: null` + `status: unreported` when no sentence matches.
- `quote` must be a substring of the declared paragraph when non-null.
- `status`: `reported`, `reported_by_agent`, `unreported`.
- `unit` may be `null`; it is never invented.

## Comparability

```json
{"dimensions": ["task", "metric", "units", "material", "pollutant", "budget"],
 "pairs": [{"a": "D1", "b": "D2",
            "dimensions": {"task": "same", "metric": "same", "units": "same",
                           "material": "same", "pollutant": "same", "budget": "unknown"},
            "comparable": true, "level": "comparable", "reasons": []}],
 "comparable_groups": [{"signature": ["adsorption", "removal efficiency", "%", "activated carbon"],
                        "documents": ["D1", "D2"]}],
 "pooling": "not_attempted",
 "pooling_reason": "effect definitions/uncertainty are not aligned; no unlike dataset or dye is pooled"}
```

`level`: `comparable`, `partial`, `not_comparable`. There is one pair for every
unordered document pair.

## Agreement

```json
{"metric": "removal efficiency", "state": "conflict",
 "documents": [{"source_document_id": "D1", "direction": 1, "label": "increase",
                "quote": "...", "paragraph_id": "P002"},
               {"source_document_id": "D2", "direction": -1, "label": "decrease",
                "quote": "...", "paragraph_id": "P002"}],
 "explanation": "Documents disagree in direction; ..."}
```

`direction`: +1, -1, 0, or null. `state`: agreement, conflict,
single_document, unclear.

## Inference

```json
{"statement": "...", "inference": true,
 "based_on": [{"document": "D1", "field": "outcome"}],
 "confidence": 0.45,
 "caveat": "Attribution is a hypothesis from the matrix, not a causal test."}
```

`inference` must be `true`. `based_on` must reference existing documents. No
inference may appear in `source_findings`.

## Contract aliases

`matrix`/`comparison_matrix` -> `matrix`; `comparability`; `agreements`;
`conflicts`; `coverage`; `synthesis`/`inferences` -> `synthesis_inferences`;
`documents`; `fields`; `source_findings`.

Unknown keys become `null` and are listed in `contract_compliance.unmapped`.

## Validator invariants

1. Core fields, case id, status, contract echo, artifact/source hashes.
2. Document ids unique; paragraph ids unique per document; non-empty text.
3. Every matrix field/document cell exists; `source_document_id` matches;
   non-null quote occurs verbatim in its paragraph.
4. Pair count = n(n-1)/2; comparable implies core dimensions are same/compatible.
5. Pooling is `not_attempted` (or a documented `descriptive_range_only`).
6. Inferences are tagged and premised; source findings have quotes and locators.
7. Coverage/counts match the arrays.
8. Single document => status not `ok`.
9. Exit 1 on structural errors; warnings for unusual states.
