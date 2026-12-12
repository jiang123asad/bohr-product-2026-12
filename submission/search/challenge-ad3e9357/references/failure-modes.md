# Failure modes: patent and technical-literature search

The governing rules: **do not invent a patent number, claim or legal status;
do not merge similar titles without a shared family/priority/application; do
not give legal advice.**

## Input

| Situation | Behaviour |
|---|---|
| `case.json` missing | `status=error`, path in `missing` |
| `case.json` unparseable | Same, with parse error |
| No records | `status=empty`, family count 0 |
| `patents`/`records` list | Read in order |
| `families` with `members` | Flattened; family id passed as hint |
| `patents` and `families` both present | Duplicate publication numbers merged once |
| Dict keyed by publication id | Map key used as `_map_id` |
| Record without publication number | Kept with empty number; `record_key`; no number invented |
| Record without title | Family title may be empty; relevance lower |
| Record without claims | `claims_available=false`, `claims_unavailable` conflict |
| Record without priority date | `priority_date=null`; no date inferred |
| Record without assignee | Assignee list empty; no owner inferred |
| Unknown jurisdiction | `unknown`; not guessed from title |
| HTML entities / full-width characters | NFKC and punctuation normalisation |

## Publication numbers

| Situation | Behaviour |
|---|---|
| `US 10,000,001 B2` | `US10000001B2` |
| `WO2020/123456A1` | `WO2020123456A1` |
| `EP3000001A1` | `EP3000001A1` |
| `JP2020-000001A` | `JP2020000001A` |
| `KR10-2020-0000001A` | `KR1020200000001A` |
| No kind code | Canonical country+body; `kind=""` |
| Unparseable | Compact raw kept; `parsed=false` |
| Duplicate canonical number | Merged once; missing fields filled |
| Duplicate with different family hints | First kept; hints recorded on the record for conflict reporting |

## Family grouping

| Situation | Behaviour |
|---|---|
| Same explicit family id | One family |
| Same priority number | One family |
| Same application number | One family |
| Title ≥0.97 + same first assignee + same priority date | One family, rule recorded |
| Similar title only | Not merged; independent relation reported |
| Same title, different priority/assignee | Separate families; `independent` |
| Same priority, different explicit family ids | One family; `family_id_conflict` |
| Same family, different priority dates | One family; `priority_date_conflict` |
| Family id reused incorrectly | Merged and flagged; not silently split |
| No ids at all | Each record is its own family; low confidence |
| Duplicate publication number | Not counted twice |

The fuzzy rule is intentionally conservative. Under-merging is preferred to
inventing a family relationship.

## Canonical member and priority

| Situation | Behaviour |
|---|---|
| Reported granted member | Highest canonical score |
| No granted status but grant date | Next preference |
| B/C/U kind code | `granted_inferred`, lower score, caveat |
| Claims only on a non-canonical member | Claims borrowed, source publication recorded |
| No member has claims | `claims_available=false` |
| No member has priority | `priority_date=null` |
| Multiple priority dates | Earliest used; all dates listed; conflict flagged |
| Multiple priority numbers | Union listed; no number invented |

## Claims

| Situation | Behaviour |
|---|---|
| Numbered string `1. ... 2. ...` | Split into claims |
| String without numbers | One claim |
| List of strings | Numbered 1..n |
| List of objects | `number`, `text`, `independent`, `dependencies` honoured |
| Claim refers to `claim 1` | Dependent, dependency [1] |
| Claim refers to `claim 1 or 2` | Dependent, dependencies [1, 2] |
| Claim refers to `claims 1-3` | Dependent, dependencies [1, 2, 3] |
| No dependency | Independent |
| Explicit `independent` boolean | Honoured |
| Empty claims list | `claims_available=false`; no invented claims |
| Unsupported claims shape | `claims_available=false` with note |
| Duplicate claim numbers | Kept but validator flags |
| Very long claim | Kept; CSV truncates at 5000 characters |

Claim type is a lexical classification, not a legal claim construction.

## Legal status

| Situation | Behaviour |
|---|---|
| Reported `granted` | `granted`, confidence `reported` |
| Reported `pending` | `pending`, confidence `reported` |
| Reported `expired`/`lapsed`/`revoked`/`abandoned` | Mapped label |
| Reported `not granted` | `pending` (negation is in the mapping) |
| Reported unmapped value | `unknown`, confidence `reported_unmapped`, raw preserved |
| No status, kind B/C/U | `granted_inferred`, confidence `inferred_kind_code`, caveat |
| No status, kind A | `unknown`, caveat |
| No as-of date | Caveat says no as-of date was supplied |
| Record-level as-of | Overrides the global date |
| Status events | Copied if supplied |
| Status asked as legal conclusion | Refused; only reported/inferred status and caveat |

No validity, enforceability, infringement or freedom-to-operate statement is
produced.

## Technical relevance

| Situation | Behaviour |
|---|---|
| Feature in title | Weight 1.0 |
| Feature in claims | Weight 0.9 |
| Feature in abstract | Weight 0.7 |
| Feature absent | `missing` |
| No features at all | `unknown` for every family; `status=partial` |
| All features missing | `none`, score 0 |
| Score ≥0.65 | `high` |
| Score 0.35–0.64 | `medium` |
| Score >0 but <0.35 | `low` |
| Synonym not present | Not matched; lexical limit disclosed |
| Translation | Not matched; lexical limit disclosed |
| Title match only | Relevance high possible, but `claim_score` may be none |
| Caller treats relevance as claim scope | Refused; `scope_note` states otherwise |

## Search log

| Situation | Behaviour |
|---|---|
| `search_log` list | Queries normalised |
| `search_log` dict | Map keys become query ids |
| Hits as list of dicts | Publication numbers extracted |
| Hits as list of strings | Normalised |
| Hits as integer | Count used; no ids |
| Hit id not in records | `unmatched_hit_ids`; no family invented |
| Query with zero hits | Kept with count 0 |
| Source timeout/403/429 | `failed_sources`; `status=partial` |
| Source named only in a query | Added with `reported` status |
| No search log | `log_available=false`; coverage not demonstrated; `status=partial` |
| Family with no query hit | Listed in `families_without_query_hit` |
| Duplicate query | Kept; alignment repeated |

A failed source is never treated as zero results and is never silently dropped.

## Contract and validation

| Situation | Behaviour |
|---|---|
| `output_contract` absent | `null`; `present=false` |
| Known key | Filled by name or alias |
| Unknown key | `null` + `unmapped` |
| Contract asks for legal conclusion | `null` + `unmapped`; `legal_caveat` explains |
| Contract not echoed verbatim | Validator error |
| Source edited after run | Source hash mismatch |
| Artifact edited after run | Artifact hash mismatch |
| Output dir missing | Created |
| Output dir not writable | Exception; no success claim |
| `validate.py` exit 1 | Fix input/rule and rerun; do not patch JSON |

## Validation failures and likely causes

| Error | Cause | Fix |
|---|---|---|
| `member total ... != input records` | a record was dropped or duplicated | preserve all unique publication numbers |
| `invented publication number` | a number was generated | use the input number or empty |
| `canonical member not in family` | canonical selection used a non-member | fix ranking |
| `priority_date is not the earliest member priority` | priority aggregation bug | use min |
| `independent claim count mismatch` | claim flags changed after count | recompute counts |
| `relevance score ... != recomputed` | score changed or features changed | recompute from text |
| `relevance feature ... not found` | feature not in title/abstract/claims | remove or fix text |
| `relevance quote not verbatim` | quote edited | rerun; never edit quotes |
| `invalid legal status label` | unmapped label | use the allowed labels |
| `missing legal status caveat` | caveat dropped | restore it |
| `not_legal_advice must be true` | disclaimer removed | restore it |
| `failed source not listed` | source status changed | retain failure |
| `artifact hash mismatch` | artifact edited | rerun |

## Non-goals and residual risks

- No legal advice or legal conclusion of any kind.
- No official family definition; grouping depends on supplied identifiers.
- Under-merging when family/priority/application ids are missing.
- Over-merging when a family id is reused; flagged but not split.
- Regex claim parsing can misread unusual multiple-dependent claims or machine
  translations.
- Kind-code status inference can be wrong; it is labelled and caveated.
- Legal status can be stale; only the as-of date is known.
- Lexical relevance misses synonyms/translations and is not claim scope.
- No patentability, validity, infringement or freedom-to-operate analysis.
