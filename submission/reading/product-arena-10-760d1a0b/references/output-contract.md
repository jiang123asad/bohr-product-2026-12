# Output contract

`result.json` is UTF-8 JSON. Documents follow manifest/material order; nodes
follow extraction order; edges follow insertion.

## Required top-level fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | case id |
| `challenge_id` | string | `product-arena-10-760d1a0b` |
| `status` | `ok \| partial \| empty \| error` | outcome |
| `output_contract` | any | verbatim case contract or `null` |
| `summary` | string | documents/nodes/edges/queries/do-not-merge |
| `artifacts` | list | `{path, kind, sha256, bytes, note}` |
| `evidence` | list | node/edge quotes and locators |
| `uncertainty` | list | no PDF pages, linearized formulas, concept scope |
| `missing` | list | missing paper/entities/relations |
| `sources` | list | `{path, sha256, status, bytes, note}` |
| `change_records` | list | `{at, action, version}` |
| `validation` | object | validator report |
| `contract_compliance` | object | preserved/mapped/unmapped/null_keys |

## Graph fields

| Field | Type | Invariant |
|---|---|---|
| `documents` | list | per-paper metadata + paragraphs |
| `document_count` | int | `len(documents)` |
| `nodes` | object | node_id -> node |
| `node_count` | int | `len(nodes)` |
| `edges` | list | direct edges only |
| `edge_count` | int | `len(edges)` |
| `inferred_edges` | list | concept-level `same_concept` only |
| `inferred_edge_count` | int | `len(inferred_edges)` |
| `aliases` | object | concept_id -> labels/sources/decision |
| `merge_log` | list | decision/basis/confidence |
| `do_not_merge` | list | conflict reason |
| `unresolved_coref` | list | pronoun/demonstrative cases |
| `queries` | list | >= 3 executed queries |
| `query_count` | int | `len(queries)` |
| `counts` | object | documents/nodes/edges/inferred/queries/do_not_merge/coref |

## Document

```json
{"source_id": "paper-1", "doi": "10.1000/x", "title": "...",
 "authors": ["Alice A"], "year": 2024, "license": "CC-BY-4.0", "version": null,
 "path": null, "sha256": "...", "sha256_verified": true,
 "metadata_source": "manifest",
 "paragraphs": [{"paragraph_id": "p-001", "text": "...", "page": null,
                  "jats_paragraph_id": "p-001", "synthetic_paragraph_id": false,
                  "source_id": "paper-1"}]}
```

`page` must be `null`; no PDF page is claimed.

## Node

```json
{"node_id": "material:paper-1:activated-carbon", "type": "material",
 "label": "Activated carbon", "concept_id": "concept:material:activated-carbon",
 "source_id": "paper-1", "aliases": ["Activated carbon"],
 "evidence": [{"source_id": "paper-1", "paragraph_id": "p-002", "page": null,
                "page_note": "JATS paragraph id; no original PDF page",
                "quote": "...", "char_span": [0, 18]}],
 "attributes": {}, "inferred": false}
```

Types: paper, researcher, material, method, task, metric, conclusion, condition,
dataset. Every node has evidence. Paper/researcher metadata evidence uses
`paragraph_id: "manifest"`.

## Edge

```json
{"edge_id": "e00001", "source": "material:paper-1:activated-carbon",
 "target": "method:paper-1:adsorption", "relation": "uses_method",
 "source_id": "paper-1", "paragraph_id": "p-001", "page": null,
 "quote": "...", "char_span": [0, 90], "evidence_strength": "direct",
 "inferred": false, "direction": "material... -> method..."}
```

Relations: authored, studies, uses_method, measures, has_condition, reports,
reported_as, compared_with, supports, contradicts, part_of. Direct edges must
have `inferred: false`.

## Inferred edge

```json
{"edge_id": "inf00001", "source": "...", "target": "...", "relation": "same_concept",
 "source_ids": ["paper-1", "paper-2"], "concept_id": "concept:metric:removal-efficiency",
 "inferred": true, "basis": "same normalized concept label",
 "do_not_merge": "concept-level similarity only; not the same sample/model/dataset/condition"}
```

## Merge log

```json
{"concept_id": "concept:metric:removal-efficiency",
 "labels": ["removal efficiency"], "sources": ["paper-1", "paper-2"],
 "decision": "merged_concept", "basis": "identical normalized label",
 "confidence": 0.9,
 "do_not_merge": "same generic concept label does not imply the same physical sample, ..."}
```

Decisions: merged_concept, merged_alias, single_paper, not_merged.

## Query

```json
{"query_id": "q1", "question": "Which materials does each paper study?",
 "executed": true, "language": "in-memory property lookup",
 "results": [{"source_id": "paper-1", "materials": ["Activated carbon"],
               "node_ids": ["..."], "evidence": [...]}],
 "unresolved": []}
```

At least 3 entries; every `executed` must be true; `results` must be present.

## Contract aliases

`graph`/`nodes` -> `nodes`; `edges`/`relations` -> `edges`; `queries`; `aliases`;
`merge_log`; `do_not_merge`; `documents`.

Unknown keys become `null` and are listed in `contract_compliance.unmapped`.

## Validator invariants

1. Core fields, case id, status, contract echo, hashes.
2. Document source ids unique; with >=2 docs, DOIs/titles are not identical
   (prevents root metadata copying); paragraph ids unique; page null.
3. Node ids key-consistent; type vocabulary; label/concept/source/evidence;
   evidence paragraph exists and quote is verbatim (manifest locator excepted).
4. Edge endpoints exist; relation vocabulary; `inferred: false`; page null;
   paragraph exists and quote verbatim (manifest excepted).
5. Inferred edges tagged `inferred: true`; endpoints exist.
6. Merge log decisions/basis; do_not_merge reasons.
7. >= 3 queries, unique ids, `executed: true`, results present.
8. Counts match.
9. `status: ok` requires >= 2 docs and >= 3 queries.
10. Exit 1 on structural errors.
