# Output contract: coverage and omission

`/app/output/result.json` always contains the fields below. Extra fields are
allowed.

## Top level

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | From the input; `unknown-case` if absent |
| `challenge_id` | string | `challenge-0467f5db` |
| `skill_version` | string | `1.1.0` |
| `status` | `ok`/`partial`/`empty`/`error` | See status rules |
| `output_contract` | any | Verbatim `case.json.output_contract` |
| `summary` | string | Coverage numbers and main caveats |
| `research_question` | string | Copied or empty |
| `reference_set` | object | Frozen set metadata and denominator accounting |
| `counts` | object | Reference, retrieval, source and supplemental counts |
| `coverage` | object | Numerator, three denominators, ratios, baseline/final/gain |
| `miss_categories` | object | Counts by omission category |
| `miss_analysis` | array | Per-miss category and locators |
| `references` | array | One entry per unique reference |
| `hits` | array of ref ids | Matched references |
| `missed` | array | Final unmatched references |
| `baseline_missed` | array | Misses before supplemental search |
| `resolved_by_supplemental` | array | Baseline misses closed by supplemental queries |
| `unmatchable` | array | Eligible references without title/identifier |
| `ineligible` | array | Retracted/excluded references |
| `retrieval` | object | Units, queries, source status and a compact record index |
| `supplemental_search` | object | Per-query/round gain, stop rule |
| `evidence` | array | Claim / source / locator |
| `uncertainty` | array of strings | Honest limits |
| `missing` | array of strings | Missing data and failed sources |
| `sources` | array | Input path, SHA-256, status |
| `artifacts` | array | Output path, kind, SHA-256 |
| `task_brief`, `task_sha256` | string | Task instructions and hash |
| `parameters` | object | Match order, thresholds, fixed-denominator flag |
| `notes` | string | Contract alias for `summary` |
| `change_records` | array | Run timestamp, action, version, detail |
| `contract_compliance` | object | `present`, `filled`, `unmapped` |
| `validation` | object | Internal self-check |

## `reference_set`

| Field | Meaning |
|---|---|
| `source` | Review/guideline name supplied with the set |
| `frozen_at` | Freeze date supplied with the set, or `""` |
| `sha256` | Hash of the raw reference list |
| `total_raw` | Number of raw reference entries |
| `unique` | Unique references after dedup |
| `duplicates` | Raw − unique |
| `duplicate_groups` | Members, reason, `retracted`, `retracted_member_ids`, `member_flags` |
| `ineligible` | `[{ref_id, reason}]` |
| `eligible` | Count |
| `unmatchable` | Ref ids |
| `matchable` | Count |
| `denominator` | `{matchable, eligible, total, origin, retrieval_dependent}` |

`denominator.origin` must name the frozen reference set.
`denominator.retrieval_dependent` must be `false`.

## `coverage`

| Field | Meaning |
|---|---|
| `numerator` | Final hit count (main + supplemental) |
| `baseline_numerator` | Hit count from main retrieval only |
| `denominator_matchable` | Primary denominator |
| `denominator_eligible` | Conservative denominator |
| `denominator_total` | All unique references |
| `coverage_matchable` | `numerator / denominator_matchable` |
| `baseline_coverage_matchable` | `baseline_numerator / denominator_matchable` |
| `coverage_eligible` | `numerator / denominator_eligible` |
| `coverage_all` | `numerator / denominator_total` |
| `absolute_gain` | `coverage_matchable − baseline_coverage_matchable` |
| `missed_count` | Final misses |
| `baseline_missed_count` | Misses before supplemental |
| `resolved_by_supplemental` | Count |
| `unmatchable_count`, `ineligible_count` | Counts |
| `denominator_origin` | Human-readable origin |
| `denominator_retrieval_dependent` | Always `false` |
| `reference_set_sha256` | Same hash as `reference_set.sha256` |

## `references[*]`

| Field | Meaning |
|---|---|
| `ref_id`, `input_id`, `source_ids`, `duplicate_count` | Identity |
| `title`, `authors`, `year`, `doi`, `pmid`, `arxiv_id`, `venue` | Metadata; missing stays empty/null |
| `source_db`, `ref_source` | Index and review provenance |
| `included`, `ineligible_reason` | Eligibility |
| `publication_status`, `is_retracted`, `retracted_member_ids` | Original and duplicate-group retraction evidence |
| `matchable` | Title or identifier present |
| `status` | `hit` / `missed` / `ineligible` / `unmatchable` |
| `baseline_status` | Status before supplemental search |
| `matched_record_ids`, `match_method`, `match_confidence`, `needs_review` | Hit evidence |
| `matched_source`, `matched_query_id` | Locator |
| `via_supplemental` | True when the hit came from a supplemental query |
| `miss_category`, `miss_evidence`, `miss_query_id` | Omission evidence |
| `best_candidate` | Closest retrieved record for a miss |

## `miss_analysis[*]`

| Field | Meaning |
|---|---|
| `ref_id`, `title`, `year`, `doi` | Reference |
| `category` | One of the eight categories |
| `confidence` | 0–1 heuristic confidence |
| `query_id`, `query`, `field`, `source`, `time_window` | Specific locator |
| `missing_terms` | Uncovered title terms for `query_term_gap` |
| `title_coverage`, `abstract_coverage` | Token coverage used by the rule |
| `evidence` | Human-readable justification |
| `suggested_fix` | Actionable next query/source/window change |
| `best_candidate` | Closest record |
| `resolved_by_supplemental` | True if a later round closed it |
| `resolved_by_query_id` | Which supplemental query closed it |

## `supplemental_search`

```
{
  "performed": true,
  "per_query": [{query_id, query, source, field, date_range, round, status,
                 new_hit_count, new_hits, cumulative_hits}],
  "per_round": [{round, new_hit_count, new_hits, queries, marginal_gain,
                 stop_evaluable}],
  "new_hits": [...],
  "new_hit_count": 4,
  "coverage_before": 0.4286,
  "coverage_after": 1.0,
  "coverage_after_scope": "full_log",
  "absolute_gain": 0.5714,
  "relative_gain": 1.0,
  "coverage_at_stop": 1.0,
  "hits_at_stop": 7,
  "new_hits_at_stop": [...],
  "full_log": {"coverage_after": 1.0, "new_hit_count": 4},
  "denominator_fixed": true,
  "denominator": 7,
  "stop_rule": {"decision": "stop", "at_round": 3, "reason": "no_new_hits",
                "min_gain": 0.01, "gain_unit": "coverage_fraction",
                "gain_range": [0, 1], "saturated": true}
}
```

Top-level `coverage_after` and gains preserve the full-supplied-log view.
`coverage_at_stop` applies the stop prefix. Failed/partial/unparsed rounds have
`stop_evaluable=false` and cannot be declared saturated. If the denominator is
zero, all supplemental coverage/gain ratios are `null` and the stop decision is
`end_of_log`, not a saturation claim.

If no supplemental queries are supplied:

```
{"performed": false, "note": "...", "marginal_gain": null, "denominator_fixed": true}
```

## Status rules

| Status | Condition |
|---|---|
| `ok` | Reference set and retrieval present; all sources ok/empty; no unmatchable refs |
| `partial` | Retrieval absent, a source failed or returned an unparsed nonempty payload, or unmatchable eligible refs exist |
| `empty` | No reference set and no retrieved records |
| `error` | Case missing/unparseable |

A coverage of 0% is valid and can be `ok`; a low coverage is not a processing
error.

## Invariants checked by `validate.py`

1. `case_id` matches.
2. Denominator counts equal the unique eligible/matchable reference counts from
   the input, not the retrieval count.
3. `denominator_retrieval_dependent` is false and the origin names the reference
   set.
4. `reference_set.sha256` matches the raw reference list.
5. Every unique reference appears exactly once in `references`.
6. `coverage.numerator` equals the number of `status=hit` references and never
   exceeds the denominator; every coverage ratio and absolute gain is recomputed
   from its numerator and fixed denominator (null when that denominator is zero).
7. Every hit has a match method and a **non-empty** `matched_record_ids` list that
   only points to records in the retrieval index.
8. Every baseline miss has a valid category, evidence and a query/field/source/
   window locator.
9. `final missed + resolved == baseline missed`.
10. Supplemental new hits sum across queries, equal `new_hit_count`, match
    `resolved_by_supplemental`, and use the fixed denominator before/after.
11. A run without supplemental queries has `marginal_gain=null`.
12. Contract, source hashes and artifact hashes are intact.

## Contract adapter

Recognised keys map to `coverage`, `reference_set`, `references`, `missed`,
`miss_categories`, `miss_analysis`, `supplemental_search`, `retrieval`/`queries`,
`sources`, `evidence`, `uncertainty`, `counts`, `notes`.

Unknown keys are `null` and appear in `contract_compliance.unmapped`.
