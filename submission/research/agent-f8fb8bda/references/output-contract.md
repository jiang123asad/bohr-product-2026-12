# Output contract — deep research synthesis

## Top-level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from input |
| `challenge_id` | string | `agent-f8fb8bda` |
| `status` | enum | ok/partial/empty/error |
| `output_contract` | any | verbatim |
| `research_question` | string | supplied or a documented fallback |
| `sub_questions` | array | ids, questions, dependencies, source |
| `papers` | array | metadata only; no full text |
| `evidence_items` | array | every evidence item, verified or not |
| `claims` | array | findings, inferences, gaps, contradictions |
| `coverage` | array | per-sub-question status |
| `contradictions` | array | unresolved pairs |
| `gaps` | array | sub-question ids with status `gap` |
| `counts` | object | papers, sub_questions, evidence_items, verified_evidence, unverified_evidence, unmapped_evidence, claims, findings, inferences, gaps, contradictions, coverage |
| `evidence` | array | run-level `{claim, source, locator}` |
| `uncertainty` | array | gaps, conflicts, unverified quotes, unmapped evidence |
| `missing` | array | absent fields/paths |
| `sources` | array | input hashes |
| `change_records` | array | run actions |
| `validation` | object | rewritten by validator |
| `contract_compliance` | object | mapped/unmapped |

## Evidence item

```json
{
  "evidence_id": "EV001",
  "paper_id": "P1",
  "sub_question_id": "SQ1",
  "quote": "Biochar amendment increased soil organic carbon by 18% ...",
  "locator": "P1#p1/§Abstract/¶2/s1",
  "direction": "increase",
  "kind": "finding",
  "verified": true,
  "mapping": "explicit",
  "outcome": "soil organic carbon",
  "value": "18%"
}
```

Unverified items have `verified: false`, a `reason`, and no claim reference.

## Claim

```json
{
  "claim_id": "CL001",
  "sub_question_id": "SQ1",
  "type": "finding | inference | gap | contradiction",
  "text": "...",
  "evidence_ids": ["EV001"],
  "paper_ids": ["P1"],
  "confidence": 0.85,
  "confidence_basis": ["4 verified evidence item(s) for SQ1",
                       "design=field_experiment",
                       "direct quote from the supplied text"],
  "evidence": [{"evidence_id": "EV001", "paper_id": "P1",
                "quote": "...", "locator": "...", "direction": "increase"}]
}
```

Invariants:

1. Every non-gap claim has at least one real evidence id.
2. Every evidence id in a claim exists in `evidence_items`.
3. `gap` claims cite no evidence.
4. `confidence` in [0,1] and `confidence_basis` non-empty.
5. Every sub-question appears in at least one claim.
6. A finding's quote is verbatim in the paper text and the locator resolves.

## Coverage

```json
{"sub_question_id": "SQ1", "question": "...", "papers": 5,
 "paper_ids": ["P1", "P2", "P3", "P4", "P6"], "evidence_items": 5,
 "status": "covered", "note": ""}
```

- `covered` = >= 2 distinct papers.
- `partial` = 1 paper.
- `gap` = 0 verified evidence.

## Contradiction

```json
{"contradiction_id": "CT001", "sub_question_id": "SQ1",
 "evidence_ids": ["EV001", "EV003"], "paper_ids": ["P1", "P3"],
 "directions": ["increase", "no_effect"], "term_overlap": 0.31,
 "resolution": "unresolved",
 "note": "Both results are reported; the snapshot does not explain the difference."}
```

## Artifacts

| File | Kind |
|---|---|
| `synthesis.md` | report |
| `evidence.csv` | evidence |
| `claims.csv` | claims |
| `coverage.csv` | coverage |
| `decomposition.json` | decomposition |

## Contract aliases

`synthesis → claims`, `evidence_table → evidence_items`, `coverage → coverage`,
`decomposition → sub_questions`, `contradictions → contradictions`,
`gaps → gaps`. Unknown keys get `null` + `unmapped`.
