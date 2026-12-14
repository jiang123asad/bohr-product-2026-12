---
name: search-coverage-omission
description: Measure how much of a frozen known-reference set a search actually retrieved, list every missed reference, attribute each omission to a specific query, field, source or time window, and measure the marginal gain of supplemental queries against the same fixed denominator. Use for 检索覆盖率与遗漏分析, 覆盖率, 漏检, 查全率, 参考集对齐, 补充检索, recall against a gold set, PRISMA-style coverage, or a coverage audit. Never defines the denominator from the retrieval results.
---

# Search coverage and omission analysis

This Skill answers a question that a result count cannot answer: **which known
relevant papers did the search miss, and why?** It builds the denominator from a
frozen reference set supplied with the case, matches each reference against the
retrieval log, reports per-reference hit status, attributes every baseline miss
to an actionable cause, and measures whether supplemental queries actually
reduced the gap.

## When to use

Use when the case contains:

- a reference set from a review, guideline, expert list or prior systematic
  search (`reference_set`, `references`, `known_references`, `gold_set`,
  `included_studies`), and
- a retrieval log: `retrieval`/`queries`/`sources`/`retrieval_runs`, or a flat
  `retrieved_records` list, optionally with `supplemental_queries`.

Typical requests: “what is our coverage against this review's reference list”,
“which known papers did we miss”, “why did we miss them”, “did the extra query
help”, “compute recall against a gold set”, “show me the omission report”.

Do **not** use for:

- live database searching or query execution (the log is supplied);
- screening relevance of a candidate set (separate Skill);
- full-text eligibility or meta-analysis;
- estimating recall without a reference set. Without a denominator there is no
  coverage number, only a count of records.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | reference set, retrieval log, optional supplemental queries, optional `output_contract` |
| `/input/task.md` | no | instructions; read, hashed, summarised in `task_brief` |

Schema variability handled by the script:

- **Reference containers**: `reference_set`, `references`, `known_references`,
  `gold_set`, `included_studies`, `seed_studies`, `citation_set`,
  `included_papers`, or `review.references`.
- **Reference shapes**: list of objects, list of title strings, dict with
  `references`/`records`/`items`/`studies`, dict keyed by reference id.
- **Retrieval containers**: `retrieval`, `search`, `retrieval_log`,
  `retrieval_runs`, `queries`, `sources`, `databases`, `search_results`.
- **Retrieval shapes**: source blocks with nested `queries`; query blocks with
  `records`; a flat `retrieved_records` list; dict keyed by record id. A query
  with zero results is still kept, because it is evidence for miss attribution.
- **Query metadata**: `query_id`, `query`, `field`/`fields`, `date_range`/
  `year_range`/`window`, `source`/`database`, `round`.
- **Supplemental**: `supplemental_queries`, `supplemental_search`,
  `supplemental_rounds`, `supplemental`; each query may carry `round`.
- **Reference fields**: `ref_id`/`id`, title, abstract, authors, year, DOI, PMID,
  arXiv id, venue, `source_db`/`indexed_in`, `included`/`eligible`/`excluded`,
  `status`, `exclusion_reason`, `full_text_available`.

## Outputs

| File | Purpose |
|---|---|
| `/app/output/result.json` | reference set, coverage arithmetic, per-reference status, miss analysis, supplemental gain, evidence, uncertainty, contract echo |
| `/app/output/coverage_matrix.csv` | one row per reference: status, match method, matched record ids, miss category, query, confidence |
| `/app/output/misses.md` | coverage statement, category table, miss table with query/field/source/window, supplemental table, limits |
| `/app/output/validation.json` | independent report from `validate.py --report` |

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract`, `summary`, `reference_set`, `counts`, `coverage`,
`miss_categories`, `miss_analysis`, `references`, `hits`, `missed`,
`baseline_missed`, `eligible_missed`, `baseline_eligible_missed`,
`resolved_by_supplemental`, `retrieval`,
`supplemental_search`, `evidence`, `uncertainty`, `missing`, `sources`,
`artifacts`, `change_records`, `validation`.

## Workflow

```bash
# Installed path: /skills/weekly-skill
# The commands below use the installed path directly.
```

### 1. Compute coverage

```bash
python "/skills/weekly-skill/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

One pass writes the full result and the two review artifacts. It always writes a
result, even when the retrieval log is empty or a source failed.

### 2. Inspect the denominator before the percentage

Read `/app/output/misses.md` and check:

1. `reference_set.sha256` and `reference_set.frozen_at` identify the exact
   reference list used. `coverage.denominator_origin` must say “frozen reference
   set supplied in case.json” and `denominator_retrieval_dependent` must be
   `false`.
2. `reference_set` reports `total_raw`, `unique`, `duplicates`,
   `ineligible`, `eligible`, `unmatchable`, `matchable`. The primary denominator
   is `matchable`; the conservative one is `eligible`. Both are derived from the
   reference set, never from retrieved records.
3. `coverage.coverage_matchable` is the primary ratio. `coverage_eligible` counts
   unmatchable references as missed; `coverage_all` counts ineligible ones in the
   denominator for transparency. All three are reported; none is hidden.
4. `miss_categories` shows the omission profile; `miss_analysis` gives each
   missed reference a query, field, source or time window.

### 3. Verify the miss attribution

For each miss, check that the evidence names an actionable locator:

- `time_window_gap` — reference year outside the query's date range;
- `source_unavailable` — the reference's index failed in this run;
- `source_gap` — the reference's index was never searched;
- `field_restriction` — query terms occur in the abstract but the query searched
  title only;
- `query_term_gap` — the best query covers too few title terms; missing terms are
  listed;
- `title_variant` — a close retrieved title fell below the match threshold;
- `identifier_gap` — no persistent identifier and no title match;
- `unmatchable_reference` — eligible reference has neither a title nor an identifier;
  it remains an explicit eligible-denominator omission with a metadata fix;
- `not_retrieved_unknown` — nothing in the log explains it; manual check needed.

A miss that cannot be attributed is labelled `not_retrieved_unknown`, not given
a generic “database coverage” excuse.

### 4. Read the supplemental log correctly

`supplemental_search` is `performed: false` when no supplemental queries are
supplied; in that case `marginal_gain` is `null` and no improvement is claimed.
When performed:

- `coverage_before` and `coverage_after` use the **same** denominator; top-level
  after/gain values are explicitly the `full_log` view;
- `coverage_at_stop` and `hits_at_stop` report the stopping prefix separately;
- `per_query[*].new_hit_count` counts references first found by that query;
- `per_round[*].new_hit_count` aggregates by round and `marginal_gain` is the
  corresponding coverage fraction in [0,1];
- `absolute_gain` is `after - before`; `relative_gain` is the fraction of
  remaining misses closed;
- `stop_rule` says `no_new_hits`, `below_threshold` or `end_of_log`; failed,
  partial and unparsed rounds cannot trigger a stop. `stop_condition_met` records
  the deterministic budget/heuristic decision, while `saturated=null` and
  `saturation_status=not_established_from_supplied_log` avoid claiming exhaustive
  saturation from a zero/low-gain prefix. Empty denominators produce null ratios.

A supplemental query that returns records but no new references has a gain of
zero. It is not reported as an improvement.

### 5. Validate

```bash
python "/skills/weekly-skill/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit code 0 means no structural errors. A separate process recomputes the frozen
reference set, raw record projection, duplicate metadata merges, baseline/final
match decisions, reference ID lists, source/query status, complete supplemental
sequence and stop prefix. It rejects injected records, unrelated real-record
matches, edited miss evidence and inconsistent contract aliases; hashes are
computed locally in the validator. Historical 1.0/1.1/1.2.0 outputs use explicit
version gates for fields/scopes introduced later.

This is raw-input validation, not an independent scientific oracle: normalisation
and matching rules are shared with `run.py` to avoid contradictory decisions.
`selftest.py` therefore adds fixed, manually specified adversarial expectations
for shared-rule failure modes instead of relying only on self-agreement.

### 6. Self-test

```bash
python "/skills/weekly-skill/scripts/selftest.py"
```

Synthetic only; prints `SELF-TEST PASS`; does not touch `/app/output`.

## Method and rubric

### 1. Freezing the reference set

`reference_hash = sha256(canonical_json(raw_reference_list))` is computed before
any matching. The reference list is deduplicated:

1. exact DOI / PMID / arXiv id;
2. otherwise near-identical title + first-author last name + year difference ≤1
   (title similarity ≥ 0.97).

Different non-empty DOIs are never title-deduplicated, even through a title-only
bridge. Every other duplicate is merged into one denominator entry and listed in
`reference_set.duplicate_groups`; the raw count and per-member retraction flags
are preserved. Missing representative metadata is filled from duplicate members,
author lists are combined, and `merged_from`/`metadata_variants` preserve field
provenance and alternatives without overwriting non-empty representative values.
Nested `reference_set.references` may contain bare title strings.

Eligibility:

- `included: false`, `eligible: false`, `excluded: true` → ineligible;
- status `retracted`/`withdrawn`/`is_retracted` → ineligible;
- `ineligible_reason` records why.

`unmatchable` = eligible but no title and no DOI/PMID/arXiv id. It stays in the
conservative denominator (`eligible`) and is excluded only from the primary
`matchable` denominator. Legacy `missed`, `baseline_missed`, `missed_count` and
`baseline_missed_count` remain matchable-only. New `eligible_missed`,
`baseline_eligible_missed` and corresponding `*_eligible_missed_count` fields,
together with `miss_analysis.category=unmatchable_reference`, retain every
eligible omission without silently changing the old field scope.

### 2. Matching ladder

Equal persistent identifiers are evaluated first. An exact DOI/PMID/arXiv match
is not discarded because a title, author or year is stale; conflicting fields
are listed in `references[*].metadata_conflicts` and `needs_review=true`. A
different non-empty identifier still blocks a purely title-based match.

After exact-ID matching, exclude title candidates with different non-empty
identifiers, conflicting known first authors, or known years more than one
apart. Then select from all remaining candidates:

| Method | Condition | Confidence |
|---|---|---:|
| `exact_doi` | normalised DOI equal | 0.99; conflicts require review |
| `exact_pmid` | PMID equal | 0.99; conflicts require review |
| `exact_arxiv` | arXiv id (version stripped) equal | 0.99; conflicts require review |
| `title_author_year_exact` | normalised title equal, compatible first-author/year, with author and year present on both sides | 0.95 |
| `title_author_year_fuzzy` | title similarity ≥0.92 (SequenceMatcher or token Jaccard), author/year present and compatible | 0.80–0.96 |
| `title_only_needs_review` | title similarity ≥0.96 but author or year missing on one side | 0.70, `needs_review` |

A hit records every matching record id, the method, the source and query, and
whether review is needed. Missing author/year cannot yield a high-confidence
title-author-year match. Title-only review never overrides a hard identifier/
author/year conflict. A rejected near-title candidate (similarity ≥0.80) keeps
its `conflict_filtered` and `metadata_conflicts` diagnostics; unrelated records
are not promoted to `best_candidate`.

No match → `missed`; the closest record is kept as `best_candidate` with its
similarity, author match, year delta, source and query.

### 3. Coverage arithmetic

```
matchable = eligible references with title or an identifier
numerator = matchable references with status hit
coverage_matchable = numerator / len(matchable)     # primary
coverage_eligible  = numerator / len(eligible)      # unmatchable count as missed
coverage_all       = numerator / len(unique refs)   # ineligible in denominator
```

The Skill never computes `hits / retrieved_records`. The denominator is fixed
before matching and does not change after supplemental search.

### 4. Miss categories and attribution evidence

Attribution runs on **baseline** retrieval (main queries only) before
supplemental search, so the omission profile is not erased by later rounds.

The best query for a reference is chosen by token coverage of the title
(2× weight) plus abstract (1×), adjusted for field-restricted queries. Categories
are tested in this order:

1. **time_window_gap** — best query covers ≥50% of title terms but its
   `date_range` excludes the reference year.
2. **source_unavailable** — the reference's `source_db` exists in the run but
   failed (timeout/rate-limit/permission).
3. **source_gap** — the reference's `source_db` was not searched at all.
4. **field_restriction** — a title-only query's terms occur in the reference
   abstract but not its title.
5. **query_term_gap** — best title coverage <0.60; `missing_terms` lists the
   uncovered title terms.
6. **title_variant** — best retrieved candidate similarity ≥0.80 with author or
   year agreement, but below the 0.92 merge threshold.
7. **identifier_gap** — no DOI/PMID/arXiv id and no title match; an
   author-year-only candidate exists.
8. **not_retrieved_unknown** — no attributable cause; manual check.

Every miss object carries `query_id`, `query`, `field`, `source`, `time_window`,
`missing_terms`, `evidence`, `suggested_fix` and `best_candidate` where
available. A category is never assigned without evidence.

### 5. Supplemental marginal gain

Supplemental units are evaluated in order. A reference that was missed at
baseline and matches a supplemental unit becomes a `new_hit` for that query.

- `per_query`: query, round, source, field, window, `new_hit_count`, `cumulative_hits`.
- `per_round`: aggregated new hits and queries.
- `absolute_gain = (hits_after - hits_before) / denominator`.
- `relative_gain = absolute_gain / (1 - coverage_before)` when baseline < 1.
- `stop_rule`: `no_new_hits` at the first successful zero-gain round;
  otherwise `below_threshold` when full-log absolute gain <0.01 after all rounds,
  otherwise `end_of_log`. Failed/partial/unparsed rounds never trigger saturation.
- `coverage_at_stop` reports the stop prefix; `coverage_after` and `full_log`
  report all supplied rounds. Empty denominators produce null ratios.

A query that returns the same records as an earlier query has zero marginal gain
and is not counted as an improvement.

### 6. Status rules

| Status | Condition |
|---|---|
| `ok` | reference set present, retrieval log present, all sources ok/empty, no unmatchable eligible refs |
| `partial` | reference set present but retrieval absent, a source failed, or unmatchable refs exist |
| `empty` | no reference set and no retrieved records |
| `error` | `case.json` missing/unparseable |

Coverage 0% is `ok` if the search ran and the reference set is valid; a low
number is a finding, not a processing failure.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing | `status=error`; no reference set invented; `missing` says why. |
| No reference set | `coverage=null`; `status=partial` if retrieval exists, `empty` otherwise. The retrieval count is **never** used as a denominator. |
| Empty reference list | `status=empty`; no coverage. |
| Reference has no title/identifier | `unmatchable`; kept in `eligible`, `eligible_missed`, `baseline_eligible_missed` and `miss_analysis`; excluded from legacy matchable-only `missed` and `matchable`; listed in `missing`. |
| Duplicate reference (DOI or title) | Merged; complementary metadata and merge provenance retained; raw count and duplicate group preserved. |
| Retracted/ineligible reference | `ineligible`, excluded from `matchable` and `eligible`; reason recorded. |
| No retrieval log | Coverage 0 with `status=partial`; every matchable eligible reference gets `not_retrieved_unknown` and “no query log” evidence; unmatchable rows retain their explicit metadata-gap category. |
| Source timeout/403 | Source status row; `source_unavailable` for references indexed there in the same baseline phase; `status=partial`. |
| Supplemental-only source failure | Kept in overall source status; never relabels a baseline `source_gap` as a baseline failure. |
| Ordinary `message: Success` / `No results` | Not an error; explicit empty records remain `empty`, while genuinely opaque nonempty payloads remain `unparsed`. |
| Query with zero results | Kept as a query unit so it can be the named cause of a miss. |
| Reference year missing | No time-window attribution; other categories apply. |
| No supplemental queries | `performed=false`, `marginal_gain=null`; no improvement claim. |
| Supplemental query returns duplicates | Zero new hits; stop rule can fire. |
| `output_contract` unknown keys | Echoed verbatim; recognised keys filled; unknown `null` + `unmapped`. |
| Contract `records`/`match` | Explicitly map to raw-record projections/per-reference match rows; declared JSON types are checked and safe adaptations recorded. |

## Limits

- Coverage is **relative to the supplied reference set**, not global recall. A
  perfect score means “we found this review's references”, not “we found
  everything”.
- The reference set may itself be incomplete or biased; the Skill cannot audit
  the review's search.
- Matching is lexical. Translated titles, heavy abbreviation and semantic
  paraphrases can be missed; those cases are `title_variant` or
  `not_retrieved_unknown`, not silently counted as hits.
- Miss attribution is evidence-based but not causal proof. It says which query,
  field, source or window is consistent with the miss, not that the database
  would have returned the paper under a different query.
- Supplemental gain is measured only on the supplied queries. No live re-run,
  no network, no credentials.
- No official score or benchmark claim.

## Minimal example (synthetic, not a formal case answer)

```bash
python "/skills/weekly-skill/scripts/run.py" \
  --input "/skills/weekly-skill/examples/mini_case.json" \
  --task "/skills/weekly-skill/examples/none.md" \
  --out /tmp/coverage_mini
python "/skills/weekly-skill/scripts/validate.py" \
  --input "/skills/weekly-skill/examples/mini_case.json" \
  --result /tmp/coverage_mini/result.json
```

The synthetic case has 9 raw references → 8 unique (one DOI duplicate), 1
retracted/ineligible, 7 eligible/matchable. Baseline retrieval hits 3/7
(42.9%). Four misses illustrate the four categories: `query_term_gap`,
`time_window_gap`, `source_gap` (embase not searched) and `field_restriction`
(title-only query, term in abstract). Five supplemental queries (three rounds)
close all four gaps: final 7/7, absolute gain +57.1%, then a zero-gain duplicate
query stops the log at round 3. See `examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py            coverage engine, matching, attribution, artifacts
scripts/validate.py       independent structural checks
scripts/selftest.py       synthetic end-to-end test
references/method.md      denominator, matching, category and gain rules
references/output-contract.md
references/failure-modes.md
examples/mini_case.json   synthetic input
examples/expected.md      synthetic expected output
```

Version 1.2.1. Python 3.10+; standard library only.
