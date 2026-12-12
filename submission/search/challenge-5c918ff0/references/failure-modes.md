# Failure modes: federated search merge

Every row below is implemented in `scripts/run.py` and, where checkable, in
`scripts/validate.py`. The governing rule: **a gap is data, not an error to
hide**.

## Input and schema

| Situation | Behaviour | Where it is visible |
|---|---|---|
| `/input/case.json` missing | `status=error`; empty records; `missing` includes `case.json`; no records fabricated | `status`, `missing`, `uncertainty` |
| `case.json` is not valid JSON | Same, with the parser message | `uncertainty[0]` |
| `case.json` is a bare list of records | Treated as one flat input; grouped by `source` if present | `source_status` |
| No `databases` key, but a flat `records` list | Grouped by the record-level `source`; unlabelled → `unspecified` | `source_status`, `uncertainty` |
| A block is a dict keyed by record id | Keys are used as fallback record ids | `record_ids` |
| A block has `records: []` | Status `empty` (unless an explicit failure status is present); retained | `source_status` |
| One block has no name | `unnamed-<n>` or `unspecified`; never silently merged into another source | `source_status` |
| Records nested under `response.results` | Adapter unwraps one nested level | `source_status` |
| Both a container and duplicated top-level records | The container wins; top-level duplicates are not counted twice | `counts` |

## Missing fields

| Situation | Behaviour |
|---|---|
| No title | Record kept; `title=""`; not eligible for fuzzy merge; counted in `missing` |
| No abstract | Merged abstract `""`; does not block DOI/title dedup |
| No year | `year=null`; fuzzy rule allows one missing year; the merged value stays null if no source supplies one |
| No DOI | `doi=""`; no DOI is invented from a title or URL |
| No authors | `authors=[]`; fuzzy merge requires the 0.97 branch and a year match |
| Unrecognised publication type | `unknown`; raw type remains in provenance |
| Field present in one source only | Kept and marked; coverage matrix shows the other sources lack it |

## Duplicate and conflict edge cases

| Situation | Behaviour |
|---|---|
| Same DOI, different titles | Merged; title conflict `medium`; longest title selected |
| Same title, different PMIDs | **Not merged**; pair recorded as `near_miss` with `distinct_pmid` |
| Preprint + published version | Merged by DOI or fuzzy title/author/year; `preprint_and_published=true`; both DOIs in provenance; DOI conflict flagged `high` if two distinct DOIs remain |
| Two different papers share a generic title | Only merged if author + year conditions hold; otherwise near-miss with reason |
| Duplicate input ids | `#2`, `#3` suffixes; `input_id` retains the original |
| A record appears twice in the same source | Same id suffixing; both rows are preserved, so the duplication is visible |
| Year differs by 1 between sources | Merged if title/author match; year conflict `high`; majority/priority selection |
| Year differs by ≥ 3 | Not merged by the fuzzy rule; near-miss explains the year delta |
| Author lists share only an initial | Not treated as an author match |
| Title is CJK | NFKC + CJK tokens; similarity still works; no transliteration is attempted |
| HTML in title/abstract | Tags stripped from display value; raw value kept in provenance |

## Source failures

| Situation | Behaviour |
|---|---|
| `status: timeout` | `source_status=timeout`; `failed_sources`; overall `partial`; missing entry |
| HTTP 429 / `rate_limited` | `rate_limited`; same treatment |
| HTTP 401/403 / `permission_denied` | `permission_denied`; same treatment |
| `ok: false` with no records | `error`; not `empty` |
| Error string contains "timeout"/"rate limit"/"auth" | Classified accordingly even if `status` is absent |
| Every source fails | `status=error`; no fabricated empty result |
| A source times out after returning a partial page | If it declares `partial`, status `partial`; records are kept; the gap is in `uncertainty` |
| Source name differs only by case/punctuation | Priority matching treats it as one name; display names remain distinct rows |

## Output and contract

| Situation | Behaviour |
|---|---|
| `output_contract` absent | `output_contract=null`; `contract_compliance.present=false` |
| Contract asks for `notes` | Filled from `summary` |
| Contract asks for an unknown key | `null` + `unmapped` entry; never invented |
| Contract is a non-object (string/list) | Echoed verbatim, `contract_compliance.note` explains no key filling |
| Output directory missing | Created automatically |
| Output directory not writable | Exception surfaces; the Skill must report the permission failure; no success claim |
| Artifact write fails midway | `result.json` still contains the failure-free core; missing artifact is visible to the validator |

## Validation failures

`validate.py` exits 1 on structural errors. Typical causes and fixes:

| Error | Cause | Fix |
|---|---|---|
| `input records not covered` | a record list was not recognised | inspect the container key; extend `CONTAINER_KEYS` |
| `source X has no status row` | a failed empty block was dropped | keep the block in `databases` with a status |
| `failed source reported as ok` | status mapping too optimistic | add the raw status to `STATUS_MAP` |
| `DOI not present in input provenance` | a DOI was synthesised or normalised differently | never synthesise; keep the raw DOI in provenance |
| `artifact hash mismatch` | artifact edited after the run | rerun `run.py`; do not hand-edit outputs |
| `output_contract was not preserved` | contract rewritten | echo the original object, fill aliases only |

## Non-goals

- The Skill cannot recover a source that never responded.
- It cannot prove that a merged identity is correct; it explains the evidence and
  flags uncertainty.
- It cannot measure global recall; absence in the supplied responses is not
  evidence of absence in the literature.
