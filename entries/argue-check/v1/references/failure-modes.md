# Failure modes — argument consistency and claim–evidence review

## Input

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| Empty manuscript | `status: empty`; no invented sections |
| No headings | whole text becomes `body`; core sections missing |
| Explicit sections dict/list | headings generated, parsed normally |
| Missing core section | one `missing_section` medium, no invented content |
| PDF without text | empty after extraction -> `status: empty` |
| Abstract has no number | abstract/results number check skipped |
| Discussion number metric unspecified | compared only with a topically overlapping results sentence |
| Results explicitly "not measured" | `unmeasured_outcome` issue; claim link `not_found` |
| Methods n absent | sample-size check `not_applicable` |
| Methods report total + arm counts | result count matching one of them is treated as reconcilable |
| Unreadable file | source status recorded; no content invented |

## Checks

| Situation | Behaviour |
|---|---|
| Abstract 18%, results 15% | `inconsistent_number` high, both quotes |
| Discussion repeats 18%, results 15% | `number_not_in_results` high |
| Same-label mortality 12% vs 8% | generic `inconsistent_number` high |
| Abstract and results p-values differ | generic `inconsistent_number` high |
| Abstract and results percentage points differ | generic `inconsistent_number` high |
| Abstract "all soils", results "no change in subsoil" | `scope_contradiction` high |
| Conclusion "universally" | `overgeneralization` high |
| Conclusion "should be applied" | `policy_overreach` medium |
| Abstract "proves" | `certainty_overclaim` high |
| "drives/reverses" with no mechanism | `causal_language` medium |
| Claims degradation, results say not measured | `unmeasured_outcome` high |
| Methods n=24, results n=12 | `sample_size_mismatch` medium, quotes with the actual n sentences |
| Abstract decreases, results increases same target | `direction_mismatch` high |
| Abstract "significantly" vs matched p = 0.12 | `statistical_inconsistency` high |
| "No significant" with p = 0.0001 | `statistical_inconsistency` high |
| "We aimed to test X"; no results sentence matches | `aims.csv` not_addressed; `review_gaps`, not an issue |
| Claim has no candidate evidence sentence | claim link `not_found`; `review_gaps`, not an issue |
| Sentence is an explicit hypothesis | link `assumption`; excluded from overclaim/causal issues |
| Sentence attributes a claim to prior studies | excluded from causal/overclaim issue triggers |

## Taxonomy

- Issue type: twelve fixed values (`inconsistent_number`,
  `number_not_in_results`, `scope_contradiction`, `overgeneralization`,
  `policy_overreach`, `certainty_overclaim`, `causal_language`,
  `unmeasured_outcome`, `sample_size_mismatch`, `direction_mismatch`,
  `statistical_inconsistency`, `missing_section`).
- Severity: high/medium/low/info.
- Overall: high/medium/low/none.
- Check status: pass/fail/not_applicable.
- Claim link status: supported/partially_supported/contradicted/not_found/
  unverified/assumption.
- Aim status: addressed/not_addressed.
- Review gap kind: claim_evidence/aim_delivery.

Do not invent an issue type for a pattern outside the list; add a new rule and
update `validate.py` together.

## Validation failures

`validate.py` fails on:

- section coverage mismatch;
- an issue locator that does not resolve;
- a quote not verbatim or attributed to the wrong section;
- a percentage not present in the manuscript;
- `inconsistent_number` without two distinct numeric values;
- universal/causal/certainty/policy issue without its cue;
- `direction_mismatch` without two quotes carrying different directions;
- `statistical_inconsistency` without an exact p-value and significance cue;
- `number_not_in_results` whose value is actually in results;
- a duplicate issue/link/aim id;
- claim link or aim text/locator that does not resolve;
- supported/partial/contradicted link without evidence;
- addressed aim without evidence, or not_addressed aim with evidence;
- review gap with an unknown kind;
- severity counts, section counts or overall that do not recompute;
- `status: ok` with issues or review gaps;
- contract not preserved verbatim or a requested key not materialised;
- a known contract alias whose value differs from its target.

## What is never done

- No external fact or citation verification.
- No raw-data re-analysis or p-value recomputation.
- No invented quote, number, section, locator or author intention.
- No claim that a missing section or unmatched aim proves misconduct.
- No promotion of a lexical `not_found` gap to a confirmed issue.
- No judgement of novelty, importance or ethics.
- No official score or baseline claim.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), it is recorded as unreadable or missing, the
result is `partial`, and the Skill does not retry, request credentials, or
invent content.
