# Method: patent families, claims and technical relevance

Version 1.0.0. Normative for `scripts/run.py` and `scripts/validate.py`.

## 1. Record adapter

A record is a dictionary. Accepted containers: top-level list, `patents`,
`records`, `publications`, `documents`, `results`, `patent_records`, or
`families` whose members are nested under `members`/`patents`/`publications`.
A dict keyed by publication number is also accepted.

Duplicate publication numbers are merged once; missing fields are filled from
the later copy. A record without a publication number is kept with an empty
number and an internal `record_key`; no number is invented.

## 2. Publication-number normalisation

Input is NFKC-normalised, uppercased and stripped of spaces, commas, slashes,
hyphens and other punctuation. The compact string is parsed as:

```
^([A-Z]{2})([0-9]{4,})([A-Z][0-9]?)?$
```

- group 1 = country/office code (`US`, `EP`, `WO`, `CN`, `JP`, `KR`, ...);
- group 2 = publication body;
- group 3 = kind code (`A1`, `B2`, `U`, ...).

Examples:

| Raw | Canonical | Country | Kind |
|---|---|---|---|
| `US 10,000,001 B2` | `US10000001B2` | US | B2 |
| `WO2020/123456 A1` | `WO2020123456A1` | WO | A1 |
| `EP3000001A1` | `EP3000001A1` | EP | A1 |
| `CN110000001A` | `CN110000001A` | CN | A |
| `JP2020-000001A` | `JP2020000001A` | JP | A |
| `KR10-2020-0000001A` | `KR1020200000001A` | KR | A |

If parsing fails, the compact string is kept and `parsed=false`; the raw string
is always preserved in `publication_number_raw`.

## 3. Family grouping

Union-find over record indices. Keys are added in this order:

| Rule | Key | Meaning |
|---|---|---|
| `explicit_family_id` | `fh:<normalised family id>` | Same declared family |
| `shared_priority_number` | `pri:<normalised priority>` | Same priority application |
| `shared_application_number` | `app:<normalised application>` | Same application |
| `fuzzy_title_assignee_priority` | title/assignee/date | Similar title + same first assignee + same priority date |

The fuzzy rule requires title similarity ≥0.97, a non-empty first assignee that
matches exactly, and an identical priority date. It is skipped when both records
carry different explicit family ids.

Consequences:

- Records with the same explicit family id are one family even if their priority
  dates differ; the difference becomes `priority_date_conflict`.
- Records linked by priority/application but carrying different family ids are
  one family with `family_id_conflict`.
- Similar titles alone never merge. Two families with identical titles but
  different priority/assignee remain separate and are reported as an
  independent pair.

`grouping_rules` records every union with its rule, key and indices.

## 4. Canonical member

Each member is scored:

| Evidence | Score |
|---|---:|
| reported legal status `granted` | 100 |
| grant date present | 60 |
| grant-type kind code (`B`, `C`, `U`) | 30 |
| claims available | 10 |

Highest score wins; ties are broken by earliest publication date then
publication number. `canonical_reason` lists the contributing evidence.
`canonical_publication_number` is always a member of the family.

A granted kind code is **not** proof of legal status; it only participates in
canonical selection and can produce `granted_inferred` when no status is
reported.

## 5. Priority

`priority_dates` is the sorted unique set of member priority dates.
`priority_date` is the earliest. `priority_numbers` is the union of normalised
priority numbers. If members disagree, the family keeps the earliest date and
records:

```json
{"type": "priority_date_conflict", "values": ["2018-01-01", "2018-06-01"],
 "detail": "members in the same family report different priority dates"}
```

Missing priority dates stay `null`; no date is inferred from a publication
number or filing date.

## 6. Claims

`claims` may be a numbered string, a list of strings, or a list of objects with
`number`, `text`, `independent`, `dependencies`.

Numbered strings are split on `^\s*(\d{1,3})[.)]\s+`. If no numbers are found,
the whole text is claim 1. A list without numbers is numbered 1..n.

Dependencies are extracted from `claim N`, `claims N-M`, `claims N to M`,
`claim N or M`, `claim N, M`. Ranges are expanded; a range wider than 50 is
clamped to its start to avoid runaway parses.

A claim is independent when it has no dependencies and does not contain
`according to`, `as claimed in`, `of claim` or `as in claim`. An explicit
`independent` boolean overrides the inference but is not silently changed.

Type is one of `method`, `apparatus`, `composition`, `use`, `computer`,
`other`, based on claim vocabulary.

Claims come from the canonical member; if it has none, the first member with
claims supplies them. `claims_source_publication` records the source. A family
with no claims has `claims_available=false` and is not assigned invented
claims.

## 7. Legal status

Reported status is mapped to:

| Label | Example raw values |
|---|---|
| `granted` | granted, active, in force, issued, registered, maintained |
| `pending` | pending, under examination, published application, not granted |
| `expired` | expired |
| `lapsed` | lapsed, ceased, not in force |
| `revoked` | revoked, invalidated, cancelled |
| `abandoned` | abandoned, withdrawn, refused |
| `published` | published, publication |
| `unknown` | no status and no grant-type kind code |
| `granted_inferred` | no status but kind code B/C/U |

`confidence` is `reported`, `reported_unmapped`, `inferred_kind_code` or
`unknown`. `as_of` comes from a record-level status date first, then the global
`legal_status_as_of`. `events` is copied if supplied.

Every family carries a caveat:

> Legal status is shown as reported or inferred from the kind code, as of the
> supplied date; it is not a legal conclusion. Verify against the official
> patent register before relying on it. This output is not legal advice.

If no as-of date exists, the caveat says so explicitly. The result sets
`not_legal_advice=true` and includes a top-level `legal_caveat`.

The package never states that a patent is valid, invalid, enforceable,
infringed, or free to operate.

## 8. Technical relevance

Query features are taken from `query_features`, `technical_features`,
`features`, `keywords` or `search_terms`. If absent, the `technical_problem` /
`query` / `search_question` is tokenised, stopwords removed, and up to 40
features are kept.

For each feature, find it in:

| Field | Weight |
|---|---:|
| title | 1.0 |
| claims (all) | 0.9 |
| abstract | 0.7 |

`score = mean(best weight per feature)`, rounded to 4 decimals. Levels:

| Score | Level |
|---|---|
| ≥ 0.65 | `high` |
| ≥ 0.35 | `medium` |
| > 0 | `low` |
| 0 | `none` |
| no features | `unknown` |

`claim_score` repeats the calculation against independent claims only;
`claim_level` uses the same thresholds (0.60 high, 0.30 medium).

`matched` records feature and fields; `missing` records unmatched features.
`evidence` holds the first four quotes with offsets. `scope_note` states that
this is lexical proximity, not claim scope, patentability, infringement or
freedom-to-operate analysis.

Term matching uses normalised substring first, then token-subset matching.
Multiword phrases are matched as phrases. This is deliberately lexical; no
embedding or generative model is used.

## 9. Independent-family relations

Every pair of families is compared:

- title similarity (SequenceMatcher on lowercased strings);
- shared query features among matched features;
- shared priority numbers;
- shared assignees.

A pair is reported when title similarity ≥0.75 or at least two query features
are shared. Relation:

| Condition | Relation | Reason |
|---|---|---|
| shared priority number | `possible_same_invention` | separate family grouping despite shared priority |
| similar title + same assignee + different priority dates | `independent` | same actor, different priority |
| similar title + different assignees | `independent` | different actor and priority |
| similar title, no shared priority/assignee | `needs_review` | may be the same invention; verify |
| shared terms only | `independent` | different priority/assignee |

Similar titles are never merged here; only the family grouping rules can merge.
`independent_relations` is sorted by descending title similarity.

## 10. Search summary

`search_log`/`queries`/`searches` entries carry `query_id`, `source`, `query`,
`date`, `status`, `hits`. Hits may be a list of publication numbers/records or
an integer count. Hit ids are normalised; ids not present in the record set are
listed in `unmatched_hit_ids` and never turned into families.

`sources`/`databases`/`source_status` may be a dict or list. Statuses in
`timeout`, `error`, `failed`, `unavailable`, `permission_denied`,
`rate_limited`, `quota_exceeded` (or containing fail/timeout/denied/error) are
`failed_sources`. They are retained and make the run `partial`; they are never
treated as zero hits.

`search_summary` reports query count, sources, failures, records, families,
jurisdictions, families by jurisdiction, families with and without a query hit,
priority-date range and per-query alignment.

## 11. Status and counts

| Condition | Status |
|---|---|
| `case.json` missing/unparseable | `error` |
| No records | `empty` |
| Failed source, no search log, any family needing review, or no query features | `partial` |
| Otherwise | `ok` |

Counts: records, families, members, granted/pending/unknown-status families,
families with/without claims, independent relations, families needing review,
failed sources.

## 12. Validation

`validate.py` checks:

- case id, status, contract echo;
- every unique input publication appears in exactly one family;
- family member count, canonical member membership, no invented number;
- earliest priority and priority-date list;
- claim count, independent/dependent count, unique claim numbers;
- relevance score recomputation and matched features;
- relevance quotes verbatim in family text;
- legal status label and caveat;
- `not_legal_advice=true`;
- source failures listed;
- counts and member totals;
- source/artifact SHA-256.

Exit 1 = structural error; warnings do not fail.

## 13. Non-goals

- No legal advice, validity, infringement, enforceability or freedom-to-operate
  opinion.
- No official family definition; grouping is based on supplied identifiers.
- No semantic relevance model, translation, or synonym expansion.
- No claim chart, claim construction, or prosecution history analysis.
- No invention of patent numbers, claims, dates, assignees or statuses.

## 14. Residual risks

- Family grouping can under-merge when priority/application/family ids are
  missing and titles differ.
- It can over-merge when a family id is reused incorrectly; the conflict is
  flagged but not automatically split.
- Claim parsing is regex-based and may misread unusual multiple-dependent
  claims or machine translations.
- Kind-code inference can be wrong; it is labelled `granted_inferred` and
  caveated.
- Legal status can be stale; the as-of date is the only temporal anchor.
- Lexical relevance misses synonyms and translations and is not claim scope.
