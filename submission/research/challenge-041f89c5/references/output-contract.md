# Output contract — novelty assessment

## Top-level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from input |
| `challenge_id` | string | `challenge-041f89c5` |
| `status` | enum | ok/partial/empty/error |
| `output_contract` | any | verbatim |
| `proposal` | object | title, abstract, methods, data, context, evaluation_plan |
| `proposal_claims` | array | claim_id, text, type, support_status |
| `prior_work` | array | normalised prior corpus |
| `assessments` | array | one per proposal claim, with comparisons |
| `project_verdict` | enum | novel/incremental/not_novel/unclear |
| `project_confidence` | number | 0–1 |
| `project_reason` | string | why |
| `scope` | string | `supplied prior-work corpus (N works)` |
| `global_novelty_claim` | bool | false |
| `live_search` | bool | false |
| `counts` | object | prior_works, claims, novel, incremental, not_novel, unclear, comparisons, missing_evidence |
| `evidence` | array | `{claim, source, locator}` |
| `uncertainty` | array | unclear claims, no-prior, scope |
| `missing` | array | absent fields |
| `sources` | array | input hashes |
| `change_records` | array | actions |
| `validation` | object | rewritten by validator |
| `contract_compliance` | object | mapped/unmapped |

## Assessment

```json
{
  "claim_id": "C1",
  "text": "We develop a hybrid model ...",
  "type": "method",
  "support_status": "proposal_evidence_present",
  "verdict": "incremental",
  "reason": "Prior W3 overlaps ...",
  "confidence": 0.65,
  "confidence_basis": ["20 content terms ...", "7 prior works ...", "best coverage 69%"],
  "closest_prior": "W3",
  "closest_coverage": 0.692,
  "comparisons": [
    {"paper_id": "W3", "title": "...", "year": 2023, "doi": "...",
     "coverage": 0.692, "jaccard": 0.31, "shared_terms": ["hybrid", "..."],
     "relation": "overlapping", "same_method_family": true,
     "differences": ["Method elements not detected in prior: ..."],
     "prior_methods": ["hybrid"], "claim_methods": ["hybrid", "process_model"]}
  ]
}
```

Invariants:

1. One assessment per proposal claim.
2. One comparison per assessment x prior work.
3. `closest_prior` is the comparison with the maximum coverage (ties by Jaccard,
   then id).
4. `relation` follows the thresholds in `references/method.md`.
5. Verdict is consistent with the closest relation and support status.
6. A performance claim flagged `asserted_without_evidence` is `unclear`.
7. `confidence` in [0,1] with a non-empty basis.

## Project verdict

- `not_novel`: all assessed claims not novel.
- `novel`: all assessed claims novel.
- `unclear`: no claim could be assessed.
- `incremental`: any other mix.

`global_novelty_claim` must be false and `scope` must name the supplied corpus.

## Missing evidence

`verdict.json.missing_evidence` lists:

- numeric/performance claims without evidence;
- too-short unclear claims;
- no prior corpus;
- missing proposal methods/data/evaluation plan;
- prior works with neither abstract nor claims.

## Artifacts

`novelty.md`, `claims.csv`, `comparisons.csv`, `prior_work.csv`, `verdict.json`.

## Contract aliases

`novelty → assessments`, `claims → assessments`, `comparisons → assessments`,
`prior_work → prior_work`, `verdict → project_verdict`. Unknown keys get `null` +
`unmapped`.
