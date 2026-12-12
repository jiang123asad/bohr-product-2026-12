# Output contract — source-linked QA

## Top-level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from `case.json` |
| `challenge_id` | string | `challenge-80dd5ddc` |
| `status` | enum | `ok`, `partial`, `empty`, `error` |
| `output_contract` | any | verbatim copy |
| `summary` | string | coverage and limits |
| `questions` / `answers` | array | one object per question, same content |
| `documents` | array | document metadata without full text |
| `version_groups` | array | version group, members, latest |
| `evidence_conflicts` | array | `CF###` records |
| `not_in_library` | array | question ids with no supporting passage |
| `evidence_table` | string | `evidence.csv` |
| `unresolved` | array | same conflicts, kept for contract compatibility |
| `counts` | object | questions, answered, not_in_library, conflicting, documents, readable_documents, blocks, evidence_sentences |
| `evidence` | array | `{claim, source, locator}` run-level evidence |
| `uncertainty` | array | absent evidence, conflicts, rejected agent answers |
| `missing` | array | document extraction errors |
| `sources` | array | input files with SHA-256 |
| `change_records` | array | run actions |
| `validation` | object | rewritten by `validate.py` |
| `contract_compliance` | object | mapped/unmapped keys |

## Answer object

```json
{
  "question_id": "Q1",
  "question": "How many jars per temperature were used in the final protocol?",
  "scope": "latest version per document group",
  "query_terms": ["jar", "temperature"],
  "matched_terms": ["jar", "temperature"],
  "missing_terms": [],
  "top_score": 3.12,
  "top_coverage": 1.0,
  "answer_sentences": [
    {"text": "Sixteen jars per temperature (15 C and 25 C) were prepared after the power check.",
     "source_id": "protocol_v2",
     "locator": "protocol_v2#p1/§Design/¶1/s1",
     "quote": "Sixteen jars per temperature (15 C and 25 C) were prepared after the power check.",
     "evidence_id": "Q1-E001", "support": "direct", "confidence": 0.90}
  ],
  "not_in_library": false,
  "answer_kind": "extractive | agent_extractive | conflicting_evidence | not_in_library",
  "confidence": 0.90,
  "evidence_conflicts": [],
  "closest_documents": [],
  "answer": "[protocol_v2 protocol_v2#p1/§Design/¶1/s1] Sixteen jars ..."
}
```

`not_in_library` answers additionally have `missing_statement`, empty
`answer_sentences`, confidence 0.0, and optionally `closest_documents`.

## Invariants checked by `validate.py`

1. Exactly one answer per input question; ids unique.
2. Every `source_id` appears in `index.json.documents`.
3. Every locator starts with its `source_id` and resolves to a block.
4. Every `quote` is a verbatim substring (whitespace-normalised) of the cited
   block.
5. Every answer sentence has non-empty `text`, `evidence_id`, `support`, and a
   confidence in [0,1].
6. `evidence_id` is globally unique.
7. `evidence.csv` has exactly the same evidence rows (id + locator).
8. `not_in_library` has no answer sentences and a non-empty missing statement.
9. Conflicts reference existing evidence ids and at least two source ids.
10. Counts match the arrays.
11. `output_contract` is preserved verbatim.

## Artifacts

| File | Kind |
|---|---|
| `answers.md` | report |
| `evidence.csv` | evidence table |
| `index.json` | index |

`index.json` contains full document text so a validator can re-segment it. Text
is hashed (`sha256` over normalised text); if the original path still exists, the
validator also re-reads and compares.

## Exit codes

`run.py` exits 2 only when `case.json` is missing/invalid. A library with no
supporting passage is a successful run with `status: partial` and
`not_in_library` answers. `validate.py` exits 1 on any structural error.
