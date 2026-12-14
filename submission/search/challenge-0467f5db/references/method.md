# Method: coverage and omission analysis

This is the normative rule set behind `scripts/run.py`. It exists to prevent the
four classic coverage failures: defining the denominator from the results,
treating “not found” as “not relevant”, giving a generic cause for every miss,
and reporting supplemental search that added nothing as an improvement.

## 1. Freeze the reference set

The reference set is read from the case before retrieval is read. Its raw list
is canonicalised and hashed:

```
reference_set.sha256 = sha256(canonical_json(raw_reference_list))
```

This hash is the freeze. It is written even when the set is empty. A reviewer
can recompute it from the input and compare; a changed reference list produces a
different hash, so coverage numbers from different lists cannot be confused.

`reference_set.source` and `reference_set.frozen_at` are copied when supplied.
The Skill does not add references, enrich them from the retrieval results, or
drop them because they were not found.

## 2. Reference deduplication

Raw references can contain the same work twice (review plus guideline, DOI plus
title-only entry). Deduplication:

1. exact DOI, PMID or arXiv id;
2. near-identical title (similarity ≥0.97) + first-author last name + year
   difference ≤1.

Different non-empty DOIs are a hard deduplication conflict, including when a
title-only entry could otherwise bridge two DOI groups. Each group produces one
denominator entry. `source_ids` keeps every raw id;
`reference_set.duplicate_groups` lists the members and preserves per-member
retraction/withdrawal flags (`retracted`, `retracted_member_ids`, `member_flags`).
The representative is the first eligible member; if all members are ineligible,
the first member. Nested `reference_set.references` lists may contain bare title
strings as well as objects.

Deduplication no longer discards complementary bibliographic metadata. Empty
representative fields are filled from group members in input order, author lists
are combined deterministically, and `matchable`/title/author keys are recomputed.
A non-empty representative value is never overwritten. `merged_from` records the
source member IDs for every fill/addition; `metadata_variants` retains differing
non-empty values (including source indexes), while `source_dbs` and `ref_sources`
retain provenance lists. These fields occur on both the representative and its
`duplicate_groups` entry and are revalidated from raw input.

## 3. Eligibility and the denominator

| State | Included in `matchable` | Included in `eligible` | Included in `total` |
|---|---:|---:|---:|
| eligible, has title or identifier | yes | yes | yes |
| eligible, no title and no identifier | no | yes | yes |
| ineligible (retracted/excluded) | no | no | yes |
| duplicate | merged | merged | one entry |

- `total` = unique references.
- `eligible` = not explicitly excluded/retracted.
- `matchable` = eligible and has at least a title or one identifier.
- `unmatchable` = eligible but no title and no identifier.

Primary coverage uses `matchable`; conservative coverage uses `eligible`
(unmatchable counted as missed); `coverage_all` uses `total` for transparency.
All three are always reported. Legacy `missed` and `baseline_missed` contain
matchable misses only; `eligible_missed` and `baseline_eligible_missed` add every
eligible unmatchable non-hit. Separate matchable/eligible counts preserve both
views. Every unmatchable row also receives
`miss_analysis.category=unmatchable_reference` and
`omission_scope=eligible_unmatchable`. No denominator is computed from retrieved
records, and supplemental search never changes it.

## 4. Matching

### 4.1 Record normalisation

Retrieved records are normalised like references: DOI lowercase and stripped of
resolver prefixes, arXiv version removed, PMID digits, title NFKC/lower/punctuation
stripped, authors parsed, year parsed. Crossref `response.message.items` and
EuropePMC `resultList.result` envelopes are supported, including Crossref
`published.date-parts` and EuropePMC `pubYear`. Non-conflicting internal record
ids retain the legacy `phase:source_id` form; collisions receive unit/record
index suffixes, so identical source ids in different queries never overwrite
one another. A retrieval record also keeps `source`, `query_id`, `query`, `field`,
`phase` and `round`.

### 4.2 Conflict filter and ladder

For title-based matching, discard every candidate with a different non-empty
persistent identifier, a different known first-author surname, or a known year
difference >1. Identifier equality is evaluated first and remains a hit even if
weak metadata conflicts; those conflicts set `needs_review=true` and are listed
in `metadata_conflicts`. Then select from all conflict-free title candidates:

1. **Identifier exact** — DOI, then PMID, then arXiv. Confidence 0.99.
2. **Title exact** — normalised title equal, first-author surnames compatible,
   year difference ≤1, and author/year present on both sides. Confidence 0.95.
3. **Fuzzy** — `max(SequenceMatcher ratio, token Jaccard)` ≥0.92 with author/year
   present on both sides. Confidence `0.80 + 2×(sim − 0.92)`, capped at 0.96.
4. **Title-only review** — similarity ≥0.96 but author or year missing on one
   side. Confidence 0.70, `needs_review=true`. The same hard-conflict filter
   applies, so title-only never overrides an author/DOI/year conflict.

A hit keeps up to five matching record ids, the method, source and query. Exact
identifier wins even when the title differs, with any conflict exposed for review
rather than silently converting a known record into a miss. Title-only evidence
never overrides a hard conflict. Missing author/year can never produce
`title_author_year_exact` or the higher-confidence fuzzy method.

### 4.3 Best candidate for misses

For a missed reference, the closest record by title similarity is retained with:
record id, title, similarity, author match, year delta, source, query. This is
the evidence used by the attribution rules and the human review queue.

## 5. Baseline vs final

- **Baseline**: only `phase=main` retrieval units. `baseline_numerator`,
  `baseline_coverage_matchable`, `baseline_missed` and `miss_analysis` come from
  this pass. Baseline omissions cover matchable misses and eligible unmatchable
  references; the numerator still counts matchable hits only.
- **Final**: main + supplemental units. `numerator`, `coverage_matchable`,
  `missed` and `resolved_by_supplemental` come from this pass.

Miss attribution always runs on the baseline, so a supplemental query cannot
erase the finding that a reference was initially missed. A resolved miss keeps
its category and gains `resolved_by_supplemental: true` and
`resolved_by_query_id`.

## 6. Miss categories

The best query for a reference is selected by:

```
score = 2 × title_token_coverage + abstract_token_coverage
```

with field-aware weights when the query is title-only or abstract-only.

Categories are evaluated in order; the first match wins.

### 6.1 `time_window_gap`

The best query covers at least 50% of the reference title and its date range
excludes the reference year. Evidence: query id, the window, the excluded year.
Fix: extend the window. If the query has no date range, this category cannot
apply.

### 6.2 `source_unavailable`

The reference declares `source_db` (or `indexed_in`) and that source exists in
the run but has status `timeout`, `rate_limited`, `permission_denied` or `error`.
Evidence: source, status, error. Fix: retry the source and merge its records.
The source failure is also a separate `retrieval.source_status` row. This
attribution works even when the failed request has no query text or query id.

### 6.3 `source_gap`

The reference declares an index that is not among the searched sources at all.
Evidence: the missing index and the list of searched sources. Fix: add the
source. This is only asserted when the reference explicitly names its index;
otherwise the Skill does not guess.

### 6.4 `field_restriction`

A title-only query has query terms that appear in the reference abstract but not
its title (`query_in_abstract ≥ 0.8`, `query_in_title ≤0.4`). Evidence: query id,
field, query-in-title coverage. Fix: search title+abstract for that query.

### 6.5 `query_term_gap`

The best query covers less than 60% of the reference title tokens. Evidence:
coverage percentage and the missing terms. Fix: add synonyms or title terms to
that query. Terms are lightly stemmed, but no semantic expansion is invented.

### 6.6 `title_variant`

A retrieved candidate has title similarity ≥0.80 with author or year agreement,
but below the 0.92 match threshold. Evidence: candidate id, similarity. Fix:
inspect the candidate; if it is the same work, add an identifier or accept the
variant. This is the human arbitration queue.

### 6.7 `identifier_gap`

The reference has no DOI/PMID/arXiv id, and the best candidate shares an author
but not enough title. Evidence: missing identifiers, candidate. Fix: add a
persistent identifier or search the exact title variant.

### 6.8 `not_retrieved_unknown`

No query, field, source or window evidence explains the miss. Evidence: the
absence of an attributable cause. Fix: manual inspection of the source index.
This is deliberately distinct from a generic “database coverage” excuse.

### 6.9 `unmatchable_reference`

An eligible reference has no title and no DOI/PMID/arXiv id. This is a
reference-metadata gap, not evidence of irrelevance and not a query-specific
causal claim. It remains in `eligible_missed`, `baseline_eligible_missed`, the
eligible denominator and `miss_analysis`, with `source=reference_set`, the inspected metadata fields,
an actionable metadata fix and `omission_scope=eligible_unmatchable`. It cannot be
resolved by supplemental matching until metadata is supplied.

Every miss object includes `query_id`, `query`, `field`, `source`, `time_window`,
`missing_terms`, `evidence`, `suggested_fix` and `best_candidate` where
available. The validator rejects a miss with no category or no evidence.

## 7. Supplemental search

Supplemental units are processed in input order. For each unit:

1. take references that are eligible, matchable and not yet hit;
2. match them against that unit's records only;
3. a match is a `new_hit` for that query; later units cannot claim it again.

Outputs:

- `per_query`: query id, text, source, field, window, round, `new_hit_count`,
  `new_hits`, `cumulative_hits`.
- `per_round`: round number, aggregated new hits, queries.
- `new_hits`: all references first found by supplemental search.
- `coverage_before`, `coverage_after`, `absolute_gain`, `relative_gain`, all on
  the fixed denominator. For compatibility these top-level after/gain values are
  explicitly `coverage_after_scope=full_log`; `full_log` contains the same view.
- `coverage_at_stop`, `hits_at_stop`, `new_hits_at_stop`, and the corresponding
  at-stop gains/query/round lists apply the stopping prefix without discarding
  later supplied evidence from the full-log view.
- Every round has `marginal_gain = new_hit_count / denominator` in [0,1]. The
  first successful round with zero gain stops with `no_new_hits`. If no such round
  occurs, full-log absolute gain <0.01 stops at the final round with
  `below_threshold`, preserving the historical best implementation's threshold
  semantics. Failed, partial or unparsed rounds cannot trigger either stop.
  Otherwise the decision is `end_of_log`. A zero/low-gain stop sets `stop_condition_met=true`
  but leaves `saturated=null` with `saturation_status=not_established_from_supplied_log`.

A query that returns records already found by main search has `new_hit_count=0`.
It is not reported as a gain. With an empty denominator, gain/coverage values
are null and no saturation is claimed; report rendering still succeeds.

## 8. Status and counts

| Status | Condition |
|---|---|
| `ok` | reference set + retrieval present, all sources ok/empty, no unmatchable refs |
| `partial` | retrieval absent, any source failed, or unmatchable refs exist |
| `empty` | no refs and no records |
| `error` | input missing/unparseable |

Counts include raw references, unique references, duplicates, ineligible,
eligible, unmatchable, matchable, hits, final misses, baseline misses, resolved
by supplemental, retrieved records, retrieval units, queries, sources, failed
sources and supplemental queries.

## 9. Determinism

- References sorted by raw input index.
- Retrieval units in input order; records in unit order.
- Miss analysis in reference order.
- Categories/counts sorted by the fixed category tuple.
- JSON `ensure_ascii=False`, 2-space indent.
- Only `change_records[*].at` and `validation.checked_at` are wall-clock.

Same input → same statuses, categories, counts, coverage and artifact bytes.

## 10. Non-goals

- No global recall claim; coverage is relative to the supplied reference set.
- No live querying or source retry.
- No semantic matching across languages.
- No causal proof that a different query would have found the paper.
- No official score.

## 11. External implementation references

Only two external practices inform this revision; no third-party code is copied:

1. [ASReview Datatools deduplication](https://github.com/asreview/asreview-datatools/blob/main/asreviewcontrib/datatools/dedup.py)
   uses persistent identifiers plus title/text similarity and can expose differing
   duplicate pairs. This revision retains similarly auditable member/variant
   evidence, then adds complementary metadata merging instead of dropping the
   duplicate row's remaining fields.
2. [pubmed-mcp systematic-review workflow](https://github.com/rsvsv/pubmed-mcp/blob/main/docs/systematic-review-workflow.md)
   checks known references as found/missing and diffs old/new query outcomes. The
   validator likewise recomputes reference ID sets and match decisions from raw
   input rather than trusting the result's own record index or summary counts.
