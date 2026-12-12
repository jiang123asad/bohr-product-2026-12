---
name: patent-technical-search
description: Patent and technical-literature search packaging with publication-number normalisation, family de-duplication, canonical-member selection, claim parsing, legal-status caveats and transparent lexical technical relevance.
---

# Patent and technical-literature search

## When to use

Use this Skill when a task supplies patent publications, a patent-family
export, or a mixed patent/technical-literature result set and asks for:

- de-duplication into patent families;
- a canonical publication per family;
- priority dates, assignees, jurisdictions and kind codes;
- claim sets split into independent and dependent claims;
- legal status with an as-of date and explicit caveats;
- technical relevance to a supplied problem;
- a distinction between members of one family and independent inventions.

It is a technical search-organisation tool. It does not give legal advice, a
freedom-to-operate opinion, a validity opinion, or a patentability conclusion.

## Inputs

| Input | Required | Notes |
|---|---|---|
| `/input/case.json` | yes | `patents`/`records`/`publications`/`documents`/`families`; each record needs a publication number or family id |
| `/input/task.md` | no | Human brief; missing is treated as empty |
| `technical_problem` / `query` / `search_question` | no | Used for relevance |
| `query_features` / `technical_features` / `keywords` | no | Preferred feature list; otherwise terms are derived from the problem |
| `search_log` / `queries` / `searches` | no | Query, source, date, hits |
| `sources` / `databases` / `source_status` | no | Status per source; failures retained |
| `legal_status_as_of` | no | Global as-of date; record-level dates override |
| `output_contract` | no | Echoed verbatim |

A record may provide `publication_number`, `application_number`,
`priority_number`, `family_id`, `title`, `abstract`, `claims`, `assignee`,
`priority_date`, `filing_date`, `publication_date`, `grant_date`,
`legal_status`, `legal_status_date`, `jurisdiction`, `kind_code`.

`families` may be a list of family objects with `members`, or a dict keyed by
family id. Flat `patents` and nested `families` can be supplied together;
duplicate publication numbers are merged once.

## Outputs

| File | Content |
|---|---|
| `result.json` | families, members, canonical member, priority, claims, legal status, relevance, search summary, counts, contract echo |
| `families.csv` | one row per family with canonical member, status, relevance and claim counts |
| `claims.csv` | one row per claim with independent flag, dependencies and type |
| `report.md` | human-readable family table, independent-family checks, legal caveats and limits |
| `validation.json` | optional validator report (`--report`) |

`result.json` always contains `case_id`, `status`, `output_contract`,
`families`, `claims`, `claims_summary`, `legal_status_summary`,
`relevance_summary`, `independent_relations`, `search_summary`,
`not_legal_advice`, `evidence`, `uncertainty`, `missing`, `sources`,
`artifacts`, `change_records`, `validation`.

## Workflow

```bash
# Installed path: /skills/weekly-skill
# The commands below use the installed path directly.
python "/skills/weekly-skill/scripts/run.py" \
  --input /input/case.json --task /input/task.md --out /app/output
python "/skills/weekly-skill/scripts/validate.py" \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

1. **Read the case.** If `case.json` is missing, write `status=error` with the
   path in `missing`; never invent a record.
2. **Normalise publication numbers.** Uppercase, strip punctuation, split
   country code, body and kind code (`US 10,000,001 B2` → `US10000001B2`;
   `WO2020/123456 A1` → `WO2020123456A1`). Keep the raw string.
3. **Group families.** Union-find over, in order:
   - explicit `family_id` / `simple_family_id` / `patent_family_id`;
   - shared normalised priority number;
   - shared application number;
   - conservative fuzzy match: title similarity ≥0.97 + same first assignee +
     same priority date.
   Different explicit family ids are not merged by title alone.
4. **Select the canonical member.** Prefer a member with reported `granted`
   status, then a grant date, then a grant-type kind code (inferred), then
   claims, then earliest publication. Record the reason.
5. **Resolve priority.** Use the earliest member priority date; list all
   priority dates and numbers; flag a conflict if members disagree.
6. **Parse claims.** Split numbered claims; mark independent when no claim
   dependency is present; extract dependencies (`claim 1`, `claims 1-3`,
   `claim 1 or 2`); classify method/apparatus/composition/use/computer/other.
7. **Record legal status.** Normalise reported status to
   `granted`/`pending`/`expired`/`lapsed`/`revoked`/`abandoned`/`published`/
   `unknown`. With no reported status, a B/C/U kind code yields
   `granted_inferred` with lower confidence. Attach the as-of date, source and
   a caveat. Never state a legal conclusion.
8. **Score technical relevance.** Match supplied query features against title,
   abstract and claims using lexical tokens. Weights: title 1.0, claims 0.9,
   abstract 0.7; score = mean best weight per feature; levels `high` ≥0.65,
   `medium` ≥0.35, `low` >0, `none` 0, `unknown` no features. Report the
   independent-claim score separately. State that this is not claim scope.
9. **Distinguish independent inventions.** Compare families pairwise. Similar
   titles are not merged without a shared priority/application/family id.
   Report pairs as `independent`, `possible_same_invention` or `needs_review`,
   with title similarity, shared features, shared priority and shared assignee.
10. **Summarise the search.** Record queries, sources, hit counts, matched and
    unmatched hit ids, failed sources, jurisdictions and families without a
    query hit. A failed source is never treated as zero results.
11. **Validate.** `validate.py` re-reads the input, checks every record belongs
    to exactly one family, canonical membership, priority dates, claim counts,
    relevance arithmetic, legal caveats, source failures, contract and hashes.

## Task rubric

| Dimension | What is checked |
|---|---|
| Publication numbers | Normalised with country/body/kind; raw preserved |
| Family de-duplication | Explicit id, priority, application, conservative fuzzy; rules recorded |
| Canonical member | Granted/grant-date/kind/claims preference, reason emitted |
| Priority | Earliest date, all dates/numbers, conflict flagged |
| Claims | Independent/dependent split, dependencies, type, source publication |
| Legal status | Reported vs inferred, as-of date, confidence, caveat, no legal advice |
| Technical relevance | Feature coverage, field weights, claim-level score, evidence quotes |
| Independent inventions | Pairwise relations with reasons; similar titles not blindly merged |
| Search coverage | Queries, sources, failures, unmatched hits, families without hits |
| Honesty | No invented patent number, claim, date, assignee, status or legal conclusion |
| Contract | `output_contract` echoed verbatim; unknown keys null + listed |

## Failure handling

| Situation | Behaviour |
|---|---|
| Missing `case.json` | `status=error`, path in `missing` |
| No records | `status=empty`, family count 0 |
| Record without publication number | Kept with `publication_number=""`, family marked; never assigned an invented number |
| Duplicate publication number | Merged once; missing fields filled |
| Conflicting family ids | Family merged by shared priority/application; `family_id_conflict` recorded |
| Conflicting priority dates | Earliest used; `priority_date_conflict` recorded |
| No claims | `claims_available=false`, `claims_unavailable` conflict, claim scope not assessed |
| No legal status | `unknown` or `granted_inferred`; `legal_status_uncertain`; caveat |
| No as-of date | Caveat explicitly says no as-of date was supplied |
| Failed source | Retained in `source_status`/`failed_sources`; `status=partial` |
| No search log | `log_available=false`; coverage not demonstrated; `status=partial` |
| No query features | Relevance `unknown` for every family; `status=partial` |
| Hit id not in records | Listed in `unmatched_hit_ids`; never invented as a family |
| Contract absent | `output_contract=null`; `present=false` |
| Validator failure | Fix input/rule and rerun; do not hand-edit results |

## Limits

- Family grouping depends on the supplied family/priority/application data;
  official family definitions can differ.
- The fuzzy rule is deliberately conservative; it will miss some families and
  will report near-duplicates rather than merging them.
- Claim parsing is regex-based; unusual claim formats, multiple dependent
  claims with complex references, and machine translations may be misparsed.
- Legal status is only as good as the supplied status and date; kind-code
  inference is not a register lookup.
- Technical relevance is lexical, not semantic; synonyms and translations are
  missed. It is not claim scope, patentability, infringement or
  freedom-to-operate analysis.
- No legal advice is given.
- No network access, no credentials, no official patent database.

## Synthetic example

`examples/mini_case.json` contains eight invented publications in five
families: a three-member granted family, a two-member granted family, a pending
Japanese method family, an independent US family with a near-identical title but
a different priority and assignee, and a Korean family with no claims and no
legal status. One source times out. `examples/expected.md` lists the exact
expected output. Run:

```bash
python /skills/weekly-skill/scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/patent_mini
python /skills/weekly-skill/scripts/validate.py --input examples/mini_case.json --result /tmp/patent_mini/result.json
python /skills/weekly-skill/scripts/selftest.py
```

All example content is marked **SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER**.
