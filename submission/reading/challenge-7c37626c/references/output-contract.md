# Output contract

`result.json` is UTF-8 JSON; equation order is MathML document order, then case
equations, then PDF order (deduplicated by equation id).

## Required top-level fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | case id |
| `challenge_id` | string | `challenge-7c37626c` |
| `status` | `ok \| partial \| empty \| error` | outcome |
| `output_contract` | any | verbatim case contract or `null` |
| `summary` | string | counts, check outcomes, proof disclaimer |
| `artifacts` | list | `{path, kind, sha256, bytes, note}` |
| `evidence` | list | equation/check locators |
| `uncertainty` | list | reconstruction, unknown symbols, no proof |
| `missing` | list | missing formulas, definitions, values |
| `sources` | list | `{path, sha256, status, bytes, note}` |
| `change_records` | list | `{at, action, version}` |
| `validation` | object | validator report |
| `contract_compliance` | object | preserved/mapped/unmapped/null_keys |

## Equation fields

| Field | Type | Invariant |
|---|---|---|
| `equations` | list | one object per formula |
| `equation_count` | int | equals `len(equations)` |
| `symbols` | object | symbol -> symbol entry |
| `symbol_count` | int | equals `len(symbols)` |
| `verification` | object | checks + counts |
| `insufficient_evidence` | bool | true only when no formula representation exists |
| `paragraph_count` | int | definition/paragraph contexts scanned |
| `counts` | object | equations/symbols/checks/pass/fail |

## Equation object

```json
{"equation_id": "eq-F", "label": "(1)",
 "latex": "F = m \\cdot a", "mathml": "<math ...>",
 "raw_text": "F=m·a", "source": "/input/artifacts/source-formulas.xml",
 "page": null, "paragraph_id": null, "bbox": null,
 "origin": "mathml", "confidence": 0.99,
 "ambiguities": [], "reconstruction": false}
```

| Field | Invariant |
|---|---|
| `equation_id` | unique; from ancestor `id`/`xml:id`, case id, or generated |
| `latex` | non-empty; structure-preserving string |
| `mathml` | original MathML or `null` |
| `source` | input path |
| `page` / `paragraph_id` / `bbox` | locator; MathML may use source+id |
| `origin` | `mathml`, `case_supplied`, `pdf_text_reconstruction` |
| `confidence` | 0..1 |
| `ambiguities` | list; PDF reconstructions must have at least one |
| `reconstruction` | true for PDF text lines |

## Symbol entry

```json
{"symbol": "F", "description": "force in N", "unit": "N", "range": null,
 "origin": "explicit", "definition_quote": "...", "page": 2,
 "paragraph_id": "p002-b003", "char_span": [0, 40],
 "equation_ids": ["eq-F"], "confidence": 0.8}
```

| Field | Invariant |
|---|---|
| `symbol` | matches the object key |
| `origin` | `explicit`, `context`, `unknown` |
| `explicit` | requires `definition_quote` + `paragraph_id` |
| `unit` | literal from the definition or `null` |
| `range` | literal interval or `null` |
| `equation_ids` | subset of existing equations |

## Verification

```json
{"checks": [...], "checks_requested": 4, "checks_executed": 4,
 "pass": 3, "fail": 1, "insufficient": 0, "error": 0,
 "proof_claimed": false,
 "note": "SymPy ... do not prove the paper's derivation."}
```

## Check object

```json
{"check_id": "num-F", "equation_id": "eq-F", "type": "numeric",
 "status": "pass", "proven": false, "method": "sympy consistency test; not a proof",
 "input": {"expression": "m*a", "values": {"m": 2, "a": 5}, "expected": 10},
 "computed": {"value": 10.0, "expected": 10.0, "abs_error": 0.0, "rel_error": 0.0},
 "expected": 10, "error": null, "notes": []}
```

| Field | Invariant |
|---|---|
| `status` | `pass`, `fail`, `insufficient`, `error` |
| `proven` | always `false` |
| `type` | dimension, numeric, limit, identity (aliases normalized) |
| `equation_id` | existing equation or `null` for a standalone check |
| `input` | the original check object |
| `computed` | result or `null` |
| `error` | reason when not pass |

## Contract aliases

`equations`/`formulas`/`derivation`/`latex`/`mathml` -> `equations`;
`symbols`/`variables` -> `symbols`; `checks`/`verification` -> `verification`.

Unknown keys become `null` and are listed in `contract_compliance.unmapped`.

## Validator invariants

1. Core fields, case id, status, contract echo, hashes.
2. Equation ids unique; latex/source present; page/paragraph/MathML locator;
   origin vocabulary; confidence in [0,1]; MathML well-formed.
3. Symbol keys match; origins valid; explicit definitions have quote+paragraph;
   equation references exist.
4. Check statuses valid; `proof: false`; referenced equations exist;
   pass/fail/insufficient/error counts match.
5. `proof_claimed: false`.
6. Counts match arrays.
7. No equations => partial/error/empty and `insufficient_evidence`; equations =>
   `insufficient_evidence` false.
8. Status `ok` => no failed/errored/insufficient checks.
9. Exit 1 on structural errors.
