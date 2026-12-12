# Output contract

`scripts/run.py` writes UTF-8 JSON to `/app/output/result.json` and exits 0 even
when the case is empty or missing; `status` and `missing` carry the failure.
`scripts/validate.py` exits 1 on structural errors.

## Top-level object

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | From `case_id`/`caseId`/`id`/`name`, else `unknown-case` |
| `challenge_id` | string | `challenge-ad3e9357` |
| `skill_version` | string | `1.0.0` |
| `status` | `ok`/`partial`/`empty`/`error` | See status rules |
| `output_contract` | object/null | Input contract echoed verbatim |
| `summary` | string | Counts and limits |
| `technical_problem` | string | Supplied problem/query |
| `query_features` | array | Features used for relevance |
| `counts` | object | Record/family/status/claim/source counts |
| `families` | array | One object per family |
| `family_summary` | array | Compact one-row-per-family view |
| `claims` | array | Flat claim list with family and source publication |
| `claims_summary` | object | Total/independent/dependent claims and families without claims |
| `legal_status_summary` | object | Counts for each status label |
| `relevance_summary` | object | Counts for each relevance level |
| `independent_relations` | array | Near-duplicate family pairs and relation |
| `grouping_rules` | array | Every family union with rule and key |
| `search_summary` | object | Queries, sources, failures, coverage, alignment |
| `not_legal_advice` | true | Mandatory disclaimer flag |
| `legal_caveat` | string | Full disclaimer |
| `evidence` | array | Relevance claim / locator / quote |
| `uncertainty` | array | Explicit limits |
| `missing` | array | Missing text, claims, status, priority, search log, features |
| `sources` | array | Path, SHA-256, status, bytes |
| `task_brief` | string | First 800 chars of `task.md` |
| `task_sha256` | string | SHA-256 of `task.md`, empty if absent |
| `parameters` | object | Levels, labels, grouping rules, disclaimer policy |
| `notes` | string | Human summary |
| `change_records` | array | At least one run record |
| `artifacts` | array | Path, MIME kind, SHA-256 |
| `contract_compliance` | object | `present`, `filled`, `unmapped` |
| `validation` | object | Self-check: `ok`, `errors`, `warnings`, `checked_at` |

### Status rules

| Condition | Status |
|---|---|
| `case.json` missing or unparseable | `error` |
| No records | `empty` |
| Failed source, no search log, any family `needs_review`, or no query features | `partial` |
| Otherwise | `ok` |

## Family object

| Field | Type | Meaning |
|---|---|---|
| `family_id` | string | Explicit id or generated `F001`, `F002`, ... |
| `family_hint` | string | Explicit id when unambiguous |
| `title` | string | Canonical title |
| `abstract` | string | Canonical abstract |
| `member_count` | int | Number of publications |
| `publication_numbers` | array | All canonical publication numbers |
| `jurisdictions` | array | Sorted jurisdictions |
| `assignees` | array | Union of assignees |
| `inventors` | array | Union of inventors |
| `priority_date` | string/null | Earliest member priority |
| `priority_dates` | array | Sorted unique member priority dates |
| `priority_numbers` | array | Union of normalised priority numbers |
| `filing_date` | string/null | Earliest filing date |
| `publication_date` | string/null | Earliest publication date |
| `grant_date` | string/null | Earliest grant date |
| `canonical_publication_number` | string | Selected member (empty if no publication number) |
| `canonical_record_key` | string | Internal record key when no publication number exists |
| `canonical_reason` | array | Why it was selected |
| `canonical_score` | int | Canonical score |
| `claims_available` | bool | Any member supplied claims |
| `claims_source_publication` | string | Member whose claims are used |
| `claims` | array | Claim objects |
| `independent_claim_numbers` | array | Numbers of independent claims |
| `independent_claim_count` | int | Count |
| `dependent_claim_count` | int | Count |
| `claim_count` | int | Total |
| `legal_status` | object | Canonical member status |
| `conflicts` | array | Priority/family/claims/status conflicts |
| `needs_review` | bool | Any conflict or uncertainty |
| `family_confidence` | string | `high`/`moderate`/`low` |
| `members` | array | Member summary objects |
| `technical_relevance` | object | Relevance result |

### Member object

```json
{
  "record_key": "R001",
  "publication_number": "US10000001B2",
  "publication_number_raw": "US10000001B2",
  "jurisdiction": "US",
  "kind_code": "B2",
  "title": "...",
  "assignees": ["Alpha Energy Inc."],
  "priority_date": "2018-01-01",
  "filing_date": "2018-01-01",
  "publication_date": "2019-07-01",
  "grant_date": "2021-06-01",
  "legal_status": {"label": "granted", "confidence": "reported", "as_of": "2026-01-15", "caveat": "..."},
  "claims_available": true,
  "independent_claim_count": 1,
  "source_index": 0
}
```

### Claim object

```json
{
  "number": 1,
  "text": "A solid-state electrolyte for a lithium battery comprising ...",
  "independent": true,
  "dependencies": [],
  "type": "composition"
}
```

`number` is unique within a family. `dependencies` are claim numbers, expanded
from ranges. `independent` is true when no dependency is present and the text
does not refer to another claim. `type` is `method`, `apparatus`,
`composition`, `use`, `computer`, or `other`.

### Legal-status object

```json
{
  "label": "granted",
  "raw": "granted",
  "as_of": "2026-01-15",
  "as_of_precision": "day",
  "source": "reported",
  "source_field": "legal_status",
  "as_of_field": "legal_status_date",
  "confidence": "reported",
  "events": [],
  "caveat": "Legal status is shown as reported ... This output is not legal advice."
}
```

Labels: `granted`, `granted_inferred`, `pending`, `expired`, `lapsed`,
`revoked`, `abandoned`, `published`, `unknown`.

`granted_inferred` means no status was reported and a B/C/U kind code was
present. It is not a register lookup.

### Relevance object

```json
{
  "features_total": 5,
  "matched": [{"feature": "solid-state electrolyte", "fields": ["title"], "weight": 1.0}],
  "missing": ["high ionic conductivity"],
  "score": 0.78,
  "level": "high",
  "claim_matched": ["solid-state electrolyte", "lithium battery"],
  "claim_score": 0.4,
  "claim_level": "medium",
  "evidence": [{"feature": "solid-state electrolyte", "fields": ["title"], "quote": "...", "offset": 0, "section": "text"}],
  "scope_note": "Technical relevance is lexical proximity ... not legal advice."
}
```

Levels: `high` ≥0.65, `medium` ≥0.35, `low` >0, `none` 0, `unknown` no features.
`claim_score` uses independent claims only.

### Search summary

```json
{
  "log_available": true,
  "query_count": 3,
  "queries": [{"query_id": "Q1", "source": "PatentsView", "query": "...", "date": "2026-11-01",
               "status": "reported", "hit_count": 3, "hit_ids": ["US10000001B2", "..."]}],
  "sources": [{"source": "PatentsView", "status": "ok", "detail": ""}],
  "failed_sources": [{"source": "J-PlatPat", "status": "timeout", "detail": "no response"}],
  "record_count": 8,
  "family_count": 5,
  "jurisdictions": {"US": 3, "EP": 1, "WO": 1, "CN": 1, "JP": 1, "KR": 1},
  "families_by_jurisdiction": {"US": 4, "EP": 1, "WO": 1, "CN": 1, "JP": 1, "KR": 1},
  "families_with_query_hit": ["F1", "F2", "F4"],
  "families_without_query_hit": ["F3", "F5"],
  "priority_date_range": {"earliest": "2018-01-01", "latest": "2020-03-01"},
  "query_alignment": [{"query_id": "Q1", "source": "PatentsView", "hit_count": 3,
                       "matched_family_ids": ["F1", "F4"], "unmatched_hit_ids": []}]
}
```

A failed source is always present in `failed_sources` and is never treated as a
zero-result source.

### Independent relation

```json
{
  "family_a": "F1",
  "family_b": "F4",
  "title_similarity": 1.0,
  "shared_features": ["solid-state electrolyte", "lithium battery"],
  "same_priority_numbers": [],
  "shared_assignees": [],
  "relation": "independent",
  "reason": "similar title but different assignee and priority"
}
```

Relations: `independent`, `possible_same_invention`, `needs_review`.

## Contract handling

- If `output_contract` is absent: `output_contract=null`,
  `contract_compliance.present=false`.
- If present: `output_contract` is the exact input object (no rewriting).
- Each key is filled from a result field of the same name, or through an alias
  (`families`, `claims`, `legal_status`, `relevance`, `search_summary`,
  `sources`, `counts`, `uncertainty`, `missing`, `summary`, `notes`,
  `case_id`).
- Unknown keys become `null` and are listed in
  `contract_compliance.unmapped`.
- `required_fields`, `fields`, `properties` and `required` containers are read
  for key names but are not themselves copied.

## Artifacts

| File | Kind | Content |
|---|---|---|
| `result.json` | `application/json` | This object |
| `families.csv` | `text/csv` | Family id, canonical publication, members, priority, assignees, jurisdictions, status, relevance, claims, review flag |
| `claims.csv` | `text/csv` | Family, publication, claim number, independent, dependencies, type, text |
| `report.md` | `text/markdown` | Family table, independent-family checks, legal caveats, limits |
| `validation.json` | `application/json` | Only with `validate.py --report` |

Each artifact has a SHA-256 in `result.artifacts`. Validation fails if an
artifact is missing or its hash differs.

## What is deliberately absent

- No legal conclusion, validity/infringement/enforceability opinion, or
  freedom-to-operate statement.
- No invented publication number, application number, priority number, claim,
  priority date, assignee, jurisdiction, kind code or legal status.
- No status inferred from a publication year or title.
- No claim text generated or completed.
- No numeric "patent strength" or "value" score.

If a caller's contract asks for a legal conclusion or a strength score, the key
is set to `null`/not produced and the limitation is stated in `uncertainty`.

## Validation contract

`validate.py` checks:

1. `case_id`, `status`, contract echo.
2. Every unique input publication appears in exactly one family; no invented
   numbers.
3. Family member count and canonical membership.
4. Earliest priority and `priority_dates`.
5. Claim count, independent/dependent count, unique claim numbers.
6. Relevance score recomputation, matched-feature presence and verbatim quotes.
7. Legal status label and caveat; `not_legal_advice=true`.
8. Failed source listed.
9. Counts, member totals and relations.
10. Source and artifact SHA-256.

Exit 0 with `ok:true` means no errors. Warnings are printed but do not fail.
