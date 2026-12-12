# Output contract — cross-section consistency

## Top-level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from input |
| `challenge_id` | string | `challenge-16d4414d` |
| `status` | enum | ok/partial/empty/error |
| `output_contract` | any | verbatim |
| `manuscript_title` | string | from input |
| `sections` | array | section, present, sentences, words, numbers, universal/causal/certainty counts, locator |
| `claims` | array | claim inventory |
| `issues` | array | located consistency issues |
| `checks` | array | check, status, detail |
| `severity_counts` | object | high/medium/low/info |
| `overall` | enum | high/medium/low/none |
| `missing_sections` | array | canonical names |
| `counts` | object | sections_present, sections_missing, claims, issues, high, medium, low, checks |
| `evidence` | array | `{claim, source, locator}` |
| `uncertainty` | array | missing sections, clean-review caveat, scope |
| `missing` | array | absent fields |
| `sources` | array | input hashes |
| `change_records` | array | actions |
| `validation` | object | rewritten by validator |
| `contract_compliance` | object | mapped/unmapped |

## Issue

```json
{
  "issue_id": "C001",
  "type": "inconsistent_number",
  "severity": "high",
  "sections": ["abstract", "results"],
  "quotes": [
    {"section": "abstract", "locator": "manuscript#p1/§Abstract/¶1/s1",
     "text": "Biochar increased soil organic carbon by 18% ..."},
    {"section": "results", "locator": "manuscript#p1/§Results/¶1/s1",
     "text": "Biochar increased soil organic carbon by 15% ..."}
  ],
  "finding": "Abstract reports 18% ... results report 15%.",
  "correction": "Use the results value in the abstract, or explain the discrepancy.",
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
8. `inconsistent_number` quotes contain at least two distinct percentages.
9. Universal/causal/certainty/policy issues contain the corresponding cue.
10. No percentage appears in an issue unless it appears in the manuscript.

## Issue types

`inconsistent_number`, `number_not_in_results`, `scope_contradiction`,
`overgeneralization`, `policy_overreach`, `certainty_overclaim`,
`causal_language`, `unmeasured_outcome`, `sample_size_mismatch`,
`missing_section`.

## Checks

```json
{"check": "abstract_results_numbers", "status": "fail",
 "detail": "1 comparable abstract-result number pair(s)"}
```

Status vocabulary: `pass`, `fail`, `not_applicable`.
Checks: abstract/results numbers, discussion/results numbers, methods/results
sample size, section presence.

## Severity

Overall is the highest issue severity, or `none`. `status` is `partial` if any
issue exists, otherwise `ok`.

## Artifacts

`consistency_report.md`, `issues.csv`, `sections.csv`, `claims.csv`.

## Contract aliases

`report → issues`, `issues → issues`, `sections → sections`, `claims → claims`.
Unknown keys get `null` + `unmapped`.
