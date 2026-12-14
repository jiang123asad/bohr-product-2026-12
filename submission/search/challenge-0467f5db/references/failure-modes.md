# Failure modes: coverage and omission

The governing rule: **the denominator belongs to the reference set, not to the
retrieval results.** Every other failure follows from that.

## Reference set

| Situation | Behaviour | Where visible |
|---|---|---|
| `case.json` missing | `status=error`; no references invented | `status`, `missing` |
| No reference set | `coverage.denominator_matchable=0`, `coverage_matchable=null`, `status=partial` if retrieval exists, `empty` otherwise | `coverage`, `missing` |
| Empty reference list | `status=empty`; no coverage claim | `status` |
| Reference set is a dict with `references` | Extracted; metadata (`source`, `frozen_at`) copied | `reference_set` |
| Reference set (including nested `reference_set.references`) is a list of title strings | Treated as title-only references; likely `identifier_gap` if missed | `references` |
| Duplicate DOI | Merged; complementary metadata/authors, raw count, merge provenance and variants preserved | `reference_set.duplicate_groups`, `references[*].metadata_merged_from/metadata_variants` |
| Duplicate title with punctuation difference | Merged when title similarity ≥0.97 + author + year, unless non-empty DOIs differ (including via a title-only bridge) | same |
| Retracted reference | `ineligible`; excluded from eligible/matchable; reason recorded | `reference_set.ineligible` |
| Duplicate group contains a retracted member | Member flag retained even when an eligible member is the representative | `duplicate_groups[*].retracted/member_flags` |
| `included: false` | Same as retracted | `ineligible_reason` |
| No title and no identifier | `unmatchable`; stays in `eligible`, excluded from `matchable`, and explicitly retained in baseline/final omissions | `unmatchable`, `missed`, `baseline_missed`, `miss_analysis`, `missing` |
| Reference year missing | No time-window attribution; other categories still apply | `miss_analysis` |
| Reference `source_db` missing | No source-gap attribution; category may be query/field/unknown | `miss_analysis` |

## Retrieval log

| Situation | Behaviour |
|---|---|
| No retrieval log | Coverage 0; every eligible reference is a miss with `not_retrieved_unknown`; `status=partial` |
| Retrieval present but zero records | Coverage 0; `status` can still be `ok` if sources are ok |
| Query with zero results | Kept as a query unit; it can be the named cause of a miss |
| Crossref / EuropePMC envelope | `response.message.items` and `resultList.result` are unwrapped; normal record matching follows |
| Nonempty response cannot be parsed | Unit/source status `unparsed`, top-level `partial`; never silently reported as a valid zero-result response |
| `success:false` or `ok:false` | Explicit failure even if records are present or another status says ok |
| Same source record id in multiple queries | First id keeps the legacy form; collisions receive unit/record index suffixes, so no dictionary collision or lost record |
| Source timeout / 429 / 403 | Source status row; `status=partial`; references indexed there get `source_unavailable`, even without query text |
| Source not in the log | References that declare it get `source_gap`; no guess for references without an index |
| Flat records without query text | Matching works; miss attribution falls back to `not_retrieved_unknown` unless a declared source failure independently supports `source_unavailable` |
| Query has `field: title` | A term found only in the abstract yields `field_restriction` |
| Query has a date range | A reference year outside it yields `time_window_gap` when title coverage ≥0.50 |
| Duplicate records across queries | Matching is by reference; duplicates do not inflate coverage |
| Duplicate query in supplemental log | Zero new hits; stop rule can fire |

## Matching

| Situation | Behaviour |
|---|---|
| Same DOI, different title | Hit `exact_doi`; metadata conflict is not a miss |
| Same title, different non-empty DOI | Hard conflict: candidate is excluded before identifier/title/title-only matching |
| Title differs by punctuation/case | Normalised title exact → hit |
| Title abbreviation | Fuzzy ≥0.92 + author/year → hit; otherwise `title_variant` |
| No author on one side | Allowed for title-only review at ≥0.96 |
| Year differs by 2 | Not a hit; best candidate recorded; miss category depends on query evidence |
| Translated title | Likely miss; `not_retrieved_unknown` or `title_variant`; not silently hit |
| Reference has DOI but retrieved record has only title | Title+author+year can still hit |
| Two references are the same work | Deduped before matching; one denominator entry |

## Supplemental search

| Situation | Behaviour |
|---|---|
| No supplemental queries | `performed=false`; `marginal_gain=null`; no improvement claim |
| Supplemental query adds nothing | `new_hit_count=0`; cumulative coverage unchanged; stop rule `no_new_hits` |
| Supplemental query adds hits | `new_hit_count`, `new_hits`, `cumulative_hits`; denominator unchanged |
| Same reference hit by two supplemental queries | Counted once, for the first query in order |
| Supplemental source failed | Its records are absent; gain is not claimed; source status is visible; the failed round is not saturation |
| Supplemental rounds out of order | Queries processed in input order; `round` copied for aggregation and stop views use round order |
| Full-log absolute gain < 0.01, with no earlier zero-gain stop | Stop rule `below_threshold` at the final round; per-round gains remain `new_hit_count / denominator` in [0,1] |
| Hits occur after an earlier stop round | `coverage_at_stop` excludes them; `coverage_after`/`full_log` retain the separately labelled full-log result |
| Empty supplemental denominator | Coverage/gain values null, `end_of_log` rather than saturation, Markdown rendering does not divide by zero |

## Output and contract

| Situation | Behaviour |
|---|---|
| `output_contract` absent | `null`; `contract_compliance.present=false` |
| Contract key `coverage` | Filled from `coverage` |
| Contract key `notes` | Filled from `summary` |
| Contract key `records` / `match` | Explicit raw-record projection / canonical per-reference match rows; content and declared type independently checked |
| Contract declares `array`/`object`/scalar type | Safe adaptation recorded in `contract_compliance.types`; incompatible values produce `type_errors` |
| Output injects a record or substitutes an unrelated match | Rejected by rebuilding `records_index` and match decisions from raw `case.json` |
| Unknown contract key | `null` + `unmapped` |
| Output dir missing | Created |
| Output dir not writable | Exception surfaces; no success claim |
| Artifact edited after run | Validator hash error; rerun `run.py` |

## Validation failures

| Error | Cause | Fix |
|---|---|---|
| `denominator_matchable ... but input has ...` | denominator was computed from retrieval or a stale set | rerun; never patch the denominator |
| `coverage numerator ... but N references are hit` | a hit row was added/removed after coverage | fix `references` and `coverage` together |
| `coverage_matchable ... numerator/denominator gives ...` | coverage ratio was edited or uses the wrong denominator | recompute every ratio from the frozen denominator |
| `hit has empty or invalid matched_record_ids` | status/method alone is being used as unsupported hit evidence | retain at least one real retrieved record id |
| `matched record ... not in raw retrieval records` | invented record id | match only supplied records |
| `records_index raw-input mismatch` | output record index was edited or is stale | rerun; never inject a record to support a hit |
| `... does not match raw-input matching` | match status/method/IDs were edited or point to an unrelated record | restore the raw-input match result |
| `missed mismatch` / `miss_analysis coverage mismatch` | an eligible unmatchable or other non-hit was dropped | restore every eligible baseline/final omission |
| `baseline misses without analysis` | attribution skipped | rerun the baseline pass |
| `miss is not tied to a query/field/source/window` | category without locator | add evidence or use `not_retrieved_unknown` with “no query log” |
| `supplemental new hits do not match resolved references` | per-query bookkeeping drift | recompute `evaluate_supplemental` |
| `supplemental coverage_before ... fixed denominator` | denominator changed after baseline | keep one frozen denominator |
| `reference_set sha256` mismatch | reference list changed | re-freeze the set and report the new hash |

## Non-goals and residual risks

- The reference set may be incomplete; coverage of an incomplete set is not
  global recall.
- Miss attribution is consistent evidence, not a controlled re-run; it cannot
  prove that a different query would have found the paper.
- Lexical matching misses translations and strong paraphrases.
- A reference with only a title and no identifier may be impossible to match
  even when the paper is present under a variant title.
- No live database, no credentials, no official score.
