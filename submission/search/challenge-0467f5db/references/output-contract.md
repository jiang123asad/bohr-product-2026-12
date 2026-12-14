# Output contract: coverage and omission

`/app/output/result.json` always contains the fields below. Extra fields are
allowed.

## Top level

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | From the input; `unknown-case` if absent |
| `challenge_id` | string | `challenge-0467f5db` |
| `skill_version` | string | `1.2.1` |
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
| `missed` | array of ref ids | Legacy scope: final eligible **matchable** non-hits |
| `eligible_missed` | array of ref ids | Every final eligible non-hit, including `unmatchable` |
| `baseline_missed` | array of ref ids | Legacy scope: baseline eligible **matchable** non-hits |
| `baseline_eligible_missed` | array of ref ids | Every baseline eligible non-hit, including `unmatchable` |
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
| `contract_compliance` | object | `present`, `filled`, `unmapped`, `required_unmapped`, `types`, `type_errors` |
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
| `duplicate_groups` | Members, reason, retraction/member flags, `merged_from` field provenance and non-destructive `metadata_variants` |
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
| `missed_count` | Legacy final miss count within the matchable denominator |
| `matchable_missed_count` | Same matchable scope, explicit alias |
| `eligible_missed_count` | All final eligible non-hits, including unmatchable references |
| `baseline_missed_count` | Legacy baseline miss count within the matchable denominator |
| `baseline_matchable_missed_count` | Same baseline matchable scope, explicit alias |
| `baseline_eligible_missed_count` | All baseline eligible non-hits, including unmatchable references |
| `resolved_by_supplemental` | Count |
| `unmatchable_count`, `ineligible_count` | Counts |
| `missed_scope` | Explicit legacy matchable-only scope |
| `omission_scope` | `all eligible references, including unmatchable` for the omission analysis/extensions |
| `denominator_origin` | Human-readable origin |
| `denominator_retrieval_dependent` | Always `false` |
| `reference_set_sha256` | Same hash as `reference_set.sha256` |

## `references[*]`

| Field | Meaning |
|---|---|
| `ref_id`, `input_id`, `source_ids`, `duplicate_count` | Identity |
| `title`, `authors`, `year`, `doi`, `pmid`, `arxiv_id`, `venue` | Merged complementary metadata; missing stays empty/null |
| `source_dbs`, `ref_sources`, `metadata_merged_from`, `metadata_variants` | Duplicate provenance and preserved alternatives; representative non-empty values are not overwritten |
| `source_db`, `ref_source` | Index and review provenance |
| `included`, `ineligible_reason` | Eligibility |
| `publication_status`, `is_retracted`, `retracted_member_ids` | Original and duplicate-group retraction evidence |
| `matchable` | Title or identifier present |
| `status` | `hit` / `missed` / `ineligible` / `unmatchable` |
| `baseline_status` | Status before supplemental search |
| `matched_record_ids`, `match_method`, `match_confidence`, `needs_review` | Hit evidence |
| `metadata_conflicts` | Exact-ID hit conflicts as `[{record_id, fields}]`; empty when none; title/fuzzy methods omit it |
| `matched_source`, `matched_query_id` | Locator |
| `via_supplemental` | True when the hit came from a supplemental query |
| `miss_category`, `miss_evidence`, `miss_query_id` | Omission evidence |
| `best_candidate` | Closest qualified record; a rejected near-title candidate may add `conflict_filtered`/`metadata_conflicts` |

## `miss_analysis[*]`

| Field | Meaning |
|---|---|
| `ref_id`, `title`, `year`, `doi` | Reference |
| `category` | One of the nine categories; `unmatchable_reference` is the deterministic eligible-metadata gap |
| `omission_scope` | `eligible_unmatchable` for an unmatchable eligible omission |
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
                "gain_range": [0, 1], "stop_condition_met": true,
                "saturated": null,
                "saturation_status": "not_established_from_supplied_log"}
}
```

Top-level `coverage_after` and gains preserve the full-supplied-log view.
`coverage_at_stop` applies the stop prefix. Failed/partial/unparsed rounds have
`stop_evaluable=false` and cannot trigger a stop. A successful zero/low-gain round
sets `stop_condition_met=true`, but this is only a deterministic stopping rule:
`saturated` remains `null` because the supplied log cannot prove exhaustive
saturation. If the denominator is zero, all supplemental coverage/gain ratios are
`null` and the decision is `end_of_log`.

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
5. Every unique reference appears exactly once in `references`; `hits`, legacy
   matchable-only `missed`/`baseline_missed`, all-eligible `eligible_missed`/
   `baseline_eligible_missed`, `resolved_by_supplemental`, `unmatchable` and
   `ineligible` are recomputed as ID sets from raw input. Version 1.2.0's
   transitional all-eligible legacy lists are accepted only under that version.
6. `coverage.numerator` equals the number of `status=hit` references and never
   exceeds the denominator; every coverage ratio and absolute gain is recomputed
   from its numerator and fixed denominator (null when that denominator is zero).
7. Baseline/final status, match method, confidence and matched IDs are recomputed
   from raw records. Every hit has a non-empty `matched_record_ids` list pointing
   to a real raw record; an unrelated real record is still rejected.
8. `retrieval.records_index` must be the exact compact projection of raw input
   records (IDs and normalised metadata), with no injected, deleted or stale rows.
9. Every baseline eligible non-hit, including `unmatchable`, has valid analysis,
   evidence and a query/field/source/window or explicit reference-metadata locator.
10. Duplicate groups and merged reference metadata are recomputed from raw input.
11. Supplemental new hits sum across queries, equal `new_hit_count`, match
    `resolved_by_supplemental`, and use the fixed denominator before/after. The
    complete per-query/per-round/stop/full-log structure is recomputed, not merely
    checked against output-provided `hits_at_stop`.
12. A run without supplemental queries has `marginal_gain=null`; no stop rule may
    claim `saturated=true`. Query units, source failures and baseline phase scopes
    are also re-derived from raw input.
13. Contract fields have explicit mappings and declared JSON types. Requested
    `records` equals the raw record projection; requested `match` equals canonical
    per-reference rows (or their declared ID-keyed object form).
14. Source hashes and artifact hashes are intact.

## Contract adapter

Canonical keys map directly to `coverage`, `reference_set`, `references`,
`missed`, `miss_categories`, `miss_analysis`, `supplemental_search`, `retrieval`,
`sources`, `evidence`, `uncertainty`, `counts`, `notes`, and the other top-level
fields. Exact aliases are resolved before legacy patterns. In particular:

| Requested key | Explicit source | Default shape |
|---|---|---|
| `records`, `retrieved_records`, `retrieval_records` | `retrieval.records_index` | Array of compact raw-record projections |
| `match`, `matches`, `match_results`, `reference_matches` | `references` | Array of canonical per-reference match rows |
| `record_count` | `retrieval.records` | Integer |
| `matched_references` | `hits` | Array of reference IDs |
| `missed_references` | `missed` | Legacy matchable-eligible non-hit IDs |
| `omissions`, `omitted_references` | `eligible_missed` | All eligible non-hit IDs, including unmatchable |
| `unmatchable_references` | `unmatchable` | Array of reference IDs |
| `query_log`, `search_log` | `retrieval.queries` | Array of query objects |
| `source_status` | `retrieval.source_status` | Array of source-status objects |
| `coverage_ratio`, `matchable_coverage` | `coverage.coverage_matchable` | Number or null |

Type declarations can be direct (`"array"`, `"list"`, `"object"`, `"string"`,
`"integer"`, `"number"`, `"boolean"` and common aliases) or JSON-Schema-style
`properties[field].type`; `required_fields`, `fields`, `properties` and `required`
are supported. In schema mode, root `$schema`, `type`, `title`, `description` and
`additionalProperties` are metadata, never fabricated output keys. Safe adaptations
include integral numeric strings such as `"2.0"` to integers and record/match arrays
to ID-keyed objects when `object` is declared; non-integral values are never rounded.
`contract_compliance.filled` records each target, `types` records declared-type
outcomes, and incompatible values appear in `type_errors` and internal validation
errors.

Unknown keys are `null` and appear in `contract_compliance.unmapped`; required ones
also appear in `required_unmapped`, while optional unknowns remain distinguishable.
Legacy aliases use explicit mappings first and word-boundary patterns second:
`unknown` is not `known`, `white` is not `hit`, and `resource` is not `source`.
The input `output_contract` itself is always echoed verbatim.
