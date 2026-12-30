# Output contract — argument consistency and claim–evidence review

## Top-level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from input |
| `challenge_id` | string | `challenge-16d4414d` |
| `status` | enum | ok/partial/empty/error |
| `output_contract` | any | verbatim |
| `manuscript_title` | string | from input |
| `sections` | array | section, present, sentences, words, numbers, universal/causal/certainty counts, locator |
| `claims` | array | claim inventory with types, direction, numbers, quantities, hypothesis/attribution flags |
| `issues` | array | confirmed located consistency issues |
| `checks` | array | four deterministic cross-section checks |
| `severity_counts` | object | high/medium/low/info |
| `overall` | enum | high/medium/low/none |
| `missing_sections` | array | canonical names |
| `counts` | object | sections_present, sections_missing, claims, issues, high, medium, low, checks |
| `claim_evidence` | array | one conservative link per abstract/discussion/conclusion claim |
| `claim_evidence_counts` | object | supported/partially_supported/contradicted/not_found/unverified/assumption |
| `aims` | array | introduction aims and delivery status |
| `aims_counts` | object | extracted, addressed, not_addressed |
| `review_gaps` | array | unresolved claim/aim links; never confirmed issues |
| `not_checked` | array | declared checks outside this review |
| `evidence` | array | per-issue and per-link verbatim evidence with locators |
| `uncertainty` | array | missing sections, gaps, clean-review caveat, scope |
| `missing` | array | absent fields |
| `sources` | array | input hashes |
| `change_records` | array | prepare/finalize actions |
| `validation` | object | rewritten by validator with ok/errors/checked |
| `contract_compliance` | object | preserved, mapped, unmapped, nulled, checks, complete, all_non_empty |
| `outputs` | object | artifact paths |

## Issue

```json
{
  "issue_id": "C001",
  "type": "inconsistent_number",
  "severity": "high",
  "sections": ["abstract", "results"],
  "quotes": [
    {"section": "abstract", "locator": "manuscript#p1/§Abstract/¶1/s1",
     "text": "..."},
    {"section": "results", "locator": "manuscript#p1/§Results/¶1/s1",
     "text": "..."}
  ],
  "finding": "Abstract reports ... while results report ...",
  "correction": "Use the results value, or explain the discrepancy.",
  "confidence": 0.9,
  "confidence_basis": ["quoted manuscript sentences"]
}
```

Invariants:

1. Unique `issue_id`.
2. `type` in the issue-type vocabulary.
3. `severity` in high/medium/low/info.
4. `finding` and `correction` non-empty.
5. `confidence` in [0,1] with a non-empty basis.
6. Every quote locator resolves and the quote is verbatim.
7. `missing_section` has no quotes; other types have at least one.
8. `inconsistent_number` quotes contain at least two distinct numeric values.
9. Universal/causal/certainty/policy issues contain the corresponding cue.
10. `direction_mismatch` has two quotes with different direction cues.
11. `statistical_inconsistency` has an exact p-value and a significance cue.
12. No percentage appears in an issue unless it appears in the manuscript.

## Issue types

`inconsistent_number`, `number_not_in_results`, `scope_contradiction`,
`overgeneralization`, `policy_overreach`, `certainty_overclaim`,
`causal_language`, `unmeasured_outcome`, `sample_size_mismatch`,
`direction_mismatch`, `statistical_inconsistency`, `missing_section`.

## Claim–evidence row

```json
{
  "link_id": "E001",
  "claim_id": "A01",
  "claim_section": "abstract",
  "claim_locator": "manuscript#p1/§Abstract/¶1/s1",
  "claim_text": "...",
  "status": "contradicted",
  "evidence_section": "results",
  "evidence_locator": "manuscript#p1/§Results/¶1/s1",
  "evidence_text": "...",
  "reason": "Same-label values differ ...",
  "match": {"shared_terms": ["..."], "shared_count": 5,
            "shared_bigrams": ["..."], "bigram_count": 2,
            "coverage": 0.833, "numeric_match": false, "match_basis": "label"},
  "confidence": 0.9
}
```

Invariants:

- unique `link_id`; `claim_id` exists in `claims`;
- `claim_locator`/`claim_text` equal the claim inventory and resolve verbatim;
- `supported`, `partially_supported`, `contradicted` require a resolving
  `evidence_locator` with a verbatim sentence in the named section;
- `not_found`/`unverified`/`assumption` may omit evidence;
- `assumption` is not counted as support;
- non-supported links not covered by an issue go to `review_gaps`.

## Aims row

```json
{"aim_id": "AIM01", "locator": "manuscript#p1/§Introduction/¶1/s2",
 "text": "...", "status": "addressed",
 "evidence_section": "results", "evidence_locator": "manuscript#p1/§Results/¶1/s1",
 "evidence_text": "...", "match": {...}, "confidence": 0.65}
```

`addressed` requires a resolving evidence locator; `not_addressed` has none.
Unmatched aims go to `review_gaps` with `kind: aim_delivery`.

## Checks

```json
{"check": "abstract_results_numbers", "status": "fail",
 "detail": "1 comparable abstract-result number pair(s)"}
```

Status vocabulary: `pass`, `fail`, `not_applicable`.
Checks: abstract/results numbers, discussion/results numbers, methods/results
sample size, section presence. The fixed count is 4; extra checks live in
`claim_evidence`/`aims`.

## Severity and status

Overall is the highest issue severity, or `none`. `status` is `partial` if any
issue or `review_gaps` exists, `ok` only for a clean reviewed manuscript,
`empty` if no text, `error` for invalid input.

## Contract aliases

`report`/`review`/`findings`/`problems` -> `issues`;
`sections`/`section_map` -> `sections`; `claims`/`claim_inventory` -> `claims`;
`claim_evidence`/`claim_evidence_map`/`ledger` -> `claim_evidence`;
`evidence`/`evidence_map` -> `evidence`; `checks` -> `checks`;
`review_gaps`/`gaps`/`unresolved` -> `review_gaps`;
`uncertainty`/`uncertainties` -> `uncertainty`;
`not_checked`/`limitations` -> `not_checked`.
Known aliases are copied as real keys. Unknown keys get `null` + `unmapped`.
`contract_compliance.complete` is true when every requested key exists;
`all_non_empty` additionally requires every value to be non-empty.

## Artifacts

`consistency_report.md`, `issues.csv`, `sections.csv`, `claims.csv`,
`claim_evidence.csv`, `aims.csv`.
