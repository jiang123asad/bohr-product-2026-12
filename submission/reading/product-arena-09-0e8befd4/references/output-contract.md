# Output contract

`result.json` is UTF-8 JSON; assertion order follows supplied order, or heuristic
reading order.

## Required top-level fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | case id |
| `challenge_id` | string | `product-arena-09-0e8befd4` |
| `status` | `ok \| partial \| empty \| error` | outcome |
| `output_contract` | any | verbatim case contract or `null` |
| `summary` | string | assertion/quality status |
| `artifacts` | list | `{path, kind, sha256, bytes, note}` |
| `evidence` | list | assertion quotes/locators |
| `uncertainty` | list | heuristic, metadata, local IDs |
| `missing` | list | text/claims/metadata |
| `sources` | list | `{path, sha256, status, bytes, note}` |
| `change_records` | list | `{at, action, version}` |
| `validation` | object | validator report |
| `contract_compliance` | object | preserved/mapped/unmapped/null_keys |

## Nanopublication fields

| Field | Type | Invariant |
|---|---|---|
| `source` | object | source_id, doi/title/authors/year/license/version or null |
| `source_count` | int | 1 if source_id |
| `paragraph_count` | int | scanned paragraphs/sentences |
| `assertions` | list | one object per assertion |
| `assertion_count` | int | equals `len(assertions)` |
| `quality` | object | verified/needs_review/rejected/by_code/supplied counts |
| `supplied_from` | string/null | case or work file |
| `counts` | object | assertions/verified/needs_review/rejected/paragraphs |

## Assertion

```json
{"assertion_id": "np-0001",
 "assertion": "Activated carbon increased removal efficiency from 60% to 85% at pH 7.",
 "subject": {"label": "Activated carbon", "entity_type": "material",
              "normalized_id": "entity:activated-carbon"},
 "predicate": {"label": "increases", "relation_id": "rel:increases", "relation_uri": null},
 "object": {"label": "removal efficiency", "entity_type": "outcome",
             "normalized_id": "entity:removal-efficiency"},
 "polarity": "positive", "conditions": "pH 7",
 "evidence": {"quote": "...", "source_id": "S1", "page": 1,
               "paragraph_id": "p001", "bbox": null, "char_span": [0, 78],
               "evidence_type": "text"},
 "source": {"source_id": "S1", "doi": "...", "title": "...", "authors": [...], "year": 2024,
             "license": "...", "version": null},
 "confidence": 0.9, "confidence_basis": "agent-supplied and quote-verified",
 "attribution": {"agent": "agent", "derived_from": "sentence"},
 "origin": "agent_supplied",
 "quality": [{"code": "overbroad_claim", "severity": "warning", "detail": "..."}],
 "status": "verified"}
```

| Field | Invariant |
|---|---|
| `assertion_id` | unique |
| `assertion` | non-empty, single claim |
| subject/object | label + entity_type + normalized_id (or null) |
| predicate | label in `RELATIONS`; `relation_id=rel:<label>` |
| polarity | positive/negative |
| evidence.quote | non-empty, verbatim in the paragraph |
| evidence locator | page or paragraph_id |
| `status` | verified/needs_review/rejected |
| `quality` | list of `{code, severity, detail}` |
| `confidence` | 0..1, provenance score |

## Quality summary

```json
{"verified": 2, "needs_review": 0, "rejected": 0,
 "supplied_assertions": 2, "accepted_supplied": 2,
 "rejected_supplied": [{"index": 3, "reason": "quote/paragraph not found verbatim"}],
 "by_code": {"overbroad_claim": 1}}
```

`accepted_supplied` counts quote/paragraph-valid items, including items later
rejected by quality checks.

## JSON-LD

Top level:

```json
{"@context": {"npx": "http://www.nanopub.org/nschema#", "rel": "https://example.org/relation/",
              "prov": "http://www.w3.org/ns/prov#", "dct": "http://purl.org/dc/terms/"},
 "@graph": [{"@id": "urn:nanopub:np-0001", "@type": "npx:Nanopublication",
             "assertion": {...}, "provenance": {...}, "pubinfo": {...}}]}
```

`@graph` length must equal `assertion_count`. Each node has `@id`, `assertion`,
`provenance` (evidence/source/attribution/confidence) and `pubinfo`
(status/quality). `rel:` is a local placeholder, not a registered ontology.

## Contract aliases

`nanopublications`/`assertions`/`claims`/`evidence` -> `assertions`;
`quality`; `sources`/`source` -> `source`.

Unknown keys become `null` and are listed in `contract_compliance.unmapped`.

## Validator invariants

1. Core fields, case id, status, contract echo, hashes.
2. Assertion ids unique; status vocabulary; subject/object/predicate present.
3. Relation id matches label.
4. Evidence quote non-empty and present in supplied source text (warn if no text
   is readable); page/paragraph locator.
5. Verified assertion has no critical quality flag.
6. Confidence in [0,1].
7. Quality summary counts, assertion_count and counts match.
8. Source metadata object present.
9. JSON-LD graph length/nodes match.
10. `status: ok` => every assertion verified and none rejected.
11. No assertions => empty/partial/error.
12. Exit 1 on structural errors.
