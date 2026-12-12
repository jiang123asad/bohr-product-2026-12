# Output contract — citation and fact check

## Top-level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from input |
| `challenge_id` | string | `challenge-cbe96f01` |
| `status` | enum | ok/partial/empty/error |
| `output_contract` | any | verbatim |
| `manuscript_title` | string/null | from input |
| `claims` | array | claim_id, text, citations, locator |
| `checks` | array | one per claim-citation |
| `references` | array | ref_id, index, metadata, text_type, used_count |
| `integrity` | object | dangling, uncited, duplicate groups, retracted |
| `counts` | object | claims, citations, references, statuses, integrity counts |
| `evidence` | array | `{claim, source, locator}` |
| `uncertainty` | array | dangling, uncited, unverifiable, scope |
| `missing` | array | absent fields |
| `sources` | array | input hashes |
| `change_records` | array | actions |
| `validation` | object | rewritten by validator |
| `contract_compliance` | object | mapped/unmapped |

## Check

```json
{
  "claim_id": "K1",
  "claim": "Biochar increased soil organic carbon by 18% in a temperate field trial.",
  "citation": "1",
  "ref_id": "R1",
  "claim_locator": "manuscript#§Results/¶1/s1",
  "status": "supported",
  "reason": "verbatim passage covers the claim",
  "quote": "Biochar increased soil organic carbon by 18% in a temperate field trial (p = 0.02).",
  "locator": "R1#p1/§Results/¶1/s1",
  "basis": "full_text",
  "coverage": 1.0,
  "shared_terms": ["..."],
  "missing_terms": [],
  "closest_quote": "...",
  "closest_locator": "R1#p1/§Results/¶1/s1",
  "numeric_match": true,
  "numeric_conflict": false
}
```

Invariants:

1. One check per claim-citation; a claim with no citation gets one `no_citation`
   check.
2. `supported`, `partially_supported`, `contradicted` require a non-empty
   `quote` + `locator`, and the quote must be verbatim in the cited reference.
3. `not_found`, `unverifiable` must not carry a support quote.
4. `basis` equals the reference `text_type` when a quote is present.
5. A `title_only` reference can never produce support.
6. Numeric marker resolution must match the reference `index`.
7. `coverage` in [0,1].

## Status vocabulary

`supported`, `partially_supported`, `contradicted`, `not_found`, `unverifiable`.

Reason vocabulary:

| Reason | Status |
|---|---|
| `verbatim passage covers the claim` | supported |
| `partial_term_coverage` | partially_supported |
| `scope_overreach`, `scope_overreach_abstract` | partially_supported |
| `direction_conflict`, `numeric_conflict` | contradicted |
| `outcome_mismatch`, `no_supporting_passage` | not_found |
| `reference_missing`, `retracted_reference`, `no_text_available`, `no_sentence_extracted`, `no_citation` | unverifiable |

## Integrity

```json
{
  "dangling_citations": [{"claim_id": "K6", "marker": "6", "reason": "No reference numbered 6."}],
  "uncited_references": ["R6", "R1b"],
  "duplicate_reference_groups": [{"group_id": "DG001", "basis": "doi", "member_ids": ["R1", "R1b"]}],
  "retracted_references": ["R7"]
}
```

## Counts

`claims`, `citations`, `references`, `supported`, `partially_supported`,
`contradicted`, `not_found`, `unverifiable`, `dangling_citations`,
`uncited_references`, `duplicate_reference_groups`, `retracted_references`.

## Artifacts

`citation_report.md`, `claims.csv`, `references.csv`, `summary.json`.

## Contract aliases

`report → checks`, `checks → checks`, `claims → checks`,
`references → references`, `integrity → integrity`. Unknown keys get `null` +
`unmapped`.
