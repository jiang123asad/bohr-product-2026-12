# Failure modes — cross-section consistency

## Input

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| Empty manuscript | `status: empty` |
| No headings | whole text becomes `body`; core sections missing |
| Explicit sections dict/list | headings generated, parsed normally |
| Missing core section | one `missing_section` medium, no invented content |
| PDF without text | empty after extraction → `status: empty` |
| Abstract has no number | abstract/results number check skipped |
| Discussion number metric unspecified | compared with all result percentages; absent → `number_not_in_results` |
| Results explicitly "not measured" | `unmeasured_outcome` still fires |
| Methods n absent | sample-size check `not_applicable` |

## Checks

| Situation | Behaviour |
|---|---|
| Abstract 18%, results 15% | `inconsistent_number` high, both quotes |
| Discussion repeats 18%, results 15% | `number_not_in_results` high |
| Abstract "all soils", results "no change in subsoil" | `scope_contradiction` high |
| Conclusion "universally" | `overgeneralization` high |
| Conclusion "should be applied" | `policy_overreach` medium |
| Abstract "proves" | `certainty_overclaim` high |
| "drives/reverses" with no mechanism | `causal_language` medium |
| Claims degradation, results say not measured | `unmeasured_outcome` high |
| Methods n=24, results n=12 | `sample_size_mismatch` medium |

## Taxonomy

- Issue type: ten fixed values.
- Severity: high/medium/low/info.
- Overall: high/medium/low/none.
- Check status: pass/fail/not_applicable.

Do not invent an issue type for a pattern outside the list; add a new rule and
update the validator together.

## Validation failures

`validate.py` fails on:

- section coverage mismatch;
- an issue locator that does not resolve;
- a quote not verbatim or attributed to the wrong section;
- a percentage not present in the manuscript;
- `inconsistent_number` without two distinct percentages;
- universal/causal/certainty/policy issue without its cue;
- `number_not_in_results` whose value is actually in results;
- a duplicate issue id;
- severity counts or overall that do not recompute;
- `status: ok` with issues;
- contract not preserved verbatim.

## What is never done

- No external fact or citation checking.
- No statistical re-analysis or causal inference.
- No invented quote, number, section or locator.
- No claim that a missing section proves misconduct.
- No judgement of novelty, importance or ethics.
- No official score or baseline claim.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.