# Output contract — systematic review

## Top-level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from input |
| `challenge_id` | string | `challenge-51977f9b` |
| `status` | enum | ok/partial/empty/error |
| `output_contract` | any | verbatim |
| `review_question` | string | supplied or fallback |
| `protocol` | object | criteria, search log, stages, snapshot flags |
| `screening` | array | one row per record |
| `included` | array | record ids |
| `excluded` | array | record ids |
| `duplicates` | array | duplicate groups |
| `prisma` | object | counts + reconciliation |
| `extraction` | array | one row per included study |
| `risk_of_bias` | array | one row per included study, six domains |
| `claims` | array | vote-count synthesis claims |
| `counts` | object | identified, duplicates_removed, screened, excluded_title_abstract, fulltext_assessed, excluded_fulltext, included, extraction_rows, risk_of_bias_rows, claims, flow_reconciled |
| `snapshot_only` | bool | true |
| `live_search` | bool | false |
| `dual_human_screening` | bool | false |
| `evidence` | array | `{claim, source, locator}` |
| `uncertainty` | array | snapshot limits, supplied labels, unreconciled flow |
| `missing` | array | absent fields |
| `sources` | array | input hashes |
| `change_records` | array | actions |
| `validation` | object | rewritten by validator |
| `contract_compliance` | object | mapped/unmapped |

## Screening row

```json
{
  "record_id": "R001",
  "title": "...",
  "year": 2020,
  "doi": "10.5555/sr.001",
  "ta_decision": "include | exclude | maybe | duplicate",
  "ta_reason_code": "all_criteria_met | E1 | I5_not_met | insufficient_info | supplied_label | duplicate",
  "ta_reason": "...",
  "ft_decision": "include | exclude | null",
  "ft_reason_code": "all_criteria_met | fulltext_not_available | E1 | null",
  "ft_reason": "...",
  "final_decision": "include | exclude",
  "stage": "deduplication | title_abstract | full_text",
  "locator": "R001#title-abstract",
  "label_source": "rule | supplied",
  "matched_criteria": [{"criterion": "I1", "evidence": "..."}],
  "failed_criteria": ["I5"],
  "evidence": "..."
}
```

Invariants:

1. Exactly one row per input record.
2. A duplicate has `stage: deduplication` and `final_decision: exclude`.
3. Any exclude has a non-empty reason code and locator.
4. `final_decision: include` implies `ta_decision: include`, `fulltext_available`
   true, and `ft_decision: include`.

## PRISMA object

```json
{
  "identified": 10,
  "duplicates_removed": 1,
  "screened": 9,
  "excluded_title_abstract": 4,
  "excluded_title_abstract_by_reason": {"E1": 1, "E2": 1, "E3": 1, "I5_not_met": 1},
  "fulltext_assessed": 5,
  "excluded_fulltext": 1,
  "excluded_fulltext_by_reason": {"fulltext_not_available": 1},
  "included": 4,
  "reconciliation": {"identified": 10, "screened": 9, "fulltext_assessed": 5}
}
```

All three equations must hold. Reason dictionaries must sum to their totals.

## Extraction row

`record_id, title, authors, year, doi, design, population, intervention,
comparator, outcome, sample_size, effect, locator`. Missing values are
`not_reported`. Exactly one row per included study.

## Risk-of-bias row

```json
{
  "record_id": "R001", "design": "field_experiment", "overall": "some_concerns",
  "selection": "low", "performance": "unclear", "detection": "unclear",
  "attrition": "low", "reporting": "unclear", "other": "unclear",
  "selection_basis": "...", "selection_locator": "R001#p1/...", "...": "..."
}
```

Allowed judgements: `low`, `some_concerns`, `high`, `unclear`. Every domain has a
basis and a locator. Overall uses the same vocabulary.

## Claim

```json
{
  "claim_id": "SR001", "type": "synthesis",
  "text": "For outcome 'soil organic carbon', 4 included studies report directions {...}. This is a vote count across the snapshot, not a pooled effect.",
  "record_ids": ["R001", "R002", "R004", "R010"],
  "evidence": [{"record_id": "R001", "locator": "...", "quote": "..."}],
  "confidence": "moderate",
  "meta_analysis": false
}
```

`meta_analysis` must be `false`; confidence is `low` or `moderate` for a vote
count, never `high`.

## Artifacts

`protocol.md`, `protocol.json`, `search_log.csv`, `screening.csv`,
`prisma_flow.json`, `extraction.csv`, `risk_of_bias.csv`, `synthesis.md`.

## Contract aliases

`protocol → protocol`, `prisma → prisma`, `screening → screening`,
`extraction → extraction`, `risk_of_bias → risk_of_bias`, `synthesis → claims`.
Unknown keys get `null` + `unmapped`.
