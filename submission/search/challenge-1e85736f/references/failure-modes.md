# Failure modes: latest literature tracking

The governing rule: **absence, delay and failure are different things**. The
Skill must never turn a missing snapshot into “nothing new”, an absent record
into “retracted”, or a late-indexed old paper into “new science”.

## Input and snapshots

| Situation | Behaviour | Where visible |
|---|---|---|
| `case.json` missing | `status=error`; no records; path in `missing` | `status`, `missing` |
| `case.json` unparseable | Same, with parser message | `uncertainty` |
| Only `current_snapshot` | Every current work `new`; `status=partial`; missing baseline | `missing`, `uncertainty` |
| Only `previous_snapshot` | Every previous work `absent`; no alerts; current retrieval failed, `status=partial` | `counts.absent`, `missing`, `snapshots.current.provided=false`, `uncertainty` |
| Explicit `current_snapshot: []` | A provided empty retrieval, not a missing snapshot; previous works are `absent` | `snapshots.current.provided=true` |
| Both snapshots empty | `status=empty`; zero counts; no alerts | `status` |
| `snapshots` is a two-element list | Interpreted as `[previous, current]` | `snapshots.source` |
| `records` tagged with `snapshot` | Split by tag | `snapshots.source` |
| A snapshot is a dict keyed by record id | Keys used as fallback ids | `record_ids` |
| Duplicate ids in one snapshot | `#2` suffix; both kept | `changes[*].current_record_ids` |
| Snapshot wrapper has `retrieved_at` | Copied to `snapshots.previous.meta` | `snapshots` |
| Current snapshot is stale (`retrieved_at` older than window end) | Not assumed current; a warning is added when detectable | `uncertainty` |

## Dates and windows

| Situation | Behaviour |
|---|---|
| No window | All dated changes in scope; `status=partial`; missing entry `window start/end` |
| `end <= start` | Window invalid; `status=partial`; no “in window” alerts |
| Naive timestamp | Attached to the window timezone; ISO echo shows the offset |
| Timestamp with `Z`/offset | Converted to the window timezone before comparison |
| Date exactly at `start` | Inside |
| Date exactly at `end` | Outside (half-open interval) |
| Year-only date | `YYYY-01-01T00:00` with `precision=year`; flagged as coarse |
| Publication at/after window end | Not `newly_indexed_old`; “old” requires publication strictly before start |
| `updated_at` differs from `added_at` | Late-index classification uses the actual entry/index date, never generic `event_date` |
| No date at all | `date_missing=true`; suppressed as `missing_event_date`; listed in `missing` |
| Invalid date string | Same as no date |
| Unknown IANA timezone | UTC fallback, `timezone_warning`, `status=partial` |
| Chinese date `2026年3月1日` | Parsed to `2026-03-01` |

## Change classification

| Situation | Behaviour |
|---|---|
| Record only in current | `new` |
| Record only in previous | `absent`, **not** `retracted`; no alert |
| Same DOI, new version | `updated/new_version` |
| Preprint with arXiv id becomes journal article with a new DOI | `updated/preprint_to_published`; one work key (`arxiv:` root) |
| Retraction notice with the same DOI | `retracted`; critical alert; current representative is the retraction row |
| Retraction notice with a different DOI but same title/author | Matched fuzzily; `retracted` |
| Correction/erratum | `updated/correction_or_erratum`; high severity |
| Title changed only in punctuation/case | `unchanged` (title key normalised) |
| Only `added_at` changed | `unchanged` (dates excluded from signature) |
| Abstract revised | `updated/metadata_update` |
| Two different papers share a title but different first authors | Not merged; two changes |
| Two records in one snapshot share a DOI | One work; `duplicates` lists both current ids |
| Same title fallback but conflicting DOI/arXiv/PMID | Not merged by title inside the snapshot; persistent identifiers win |
| Explicit relation uses a title | Followed only when exactly one other work cluster has that normalized title |
| Relation title matches multiple distinct clusters | Ambiguous reference; no title-based union |
| Same work appears in both snapshots under two ids | One cluster; `key_derivation` shows identifier/relation match |
| Work has no DOI/arXiv/PMID | Title+author+year key; fallback is labelled; may be unstable if the title changes |

## Alerts

| Situation | Behaviour |
|---|---|
| Unchanged work | No candidate, no alert |
| Absent work | No alert |
| New paper published before the window, indexed in it | `newly_indexed_old`; suppressed by default |
| `include_newly_indexed_old=true` | Alert sent with subtype `newly_indexed_old` |
| Missing date | Suppressed `missing_event_date` |
| Outside window | Suppressed `outside_window` |
| Already in `--state` | Suppressed `already_delivered` |
| Same work alerted within cooldown | Suppressed `cooldown` (unless critical/high) |
| More candidates than budget | `budget_exceeded`; critical/retraction sorted first |
| Retraction in same window as prior alert | Critical overrides cooldown |
| Duplicate alert id within a run | Not possible: one alert per work/change; ids are deduplicated by construction |
| Malformed state file | Treated as empty state; run succeeds; warning in `uncertainty` |
| State points to a different case | Ids simply do not match; no suppression; the result echoes the state ids it read |

## Output and contract

| Situation | Behaviour |
|---|---|
| `output_contract` absent | `null`; `contract_compliance.present=false` |
| Contract key `new_records` etc. | Filled from the same-named field |
| Contract key `notes` | Filled from `summary` |
| Unknown contract key | `null` + `unmapped` |
| Output dir missing | Created |
| Output dir not writable | Exception surfaces; no success claim |
| Artifact hash mismatch | Validator error; rerun `run.py` |
| Change evidence missing or inconsistent | Validator error naming the work; every member id, index, identifier and raw/parsed date must match the input |

## Validation failures

| Error | Likely cause | Fix |
|---|---|---|
| `input records not covered` | a snapshot shape not recognised | add the wrapper key to `SNAPSHOT_LIST_KEYS` |
| `change counts sum to ...` | a cluster was emitted twice | check `work_key` uniqueness |
| `a record appears in more than one change` | fuzzy over-merging across clusters | tighten the cross-snapshot threshold or check relations |
| `absence was reported as retraction` | status heuristic misfired | use an explicit status; do not infer retraction from absence |
| `more alerts than max_alerts_per_window` | budget not applied | inspect `build_alerts` sorting |
| `window timezone was not preserved` | timezone alias lost | check `extract_window` |
| `artifact hash mismatch` | output edited after run | rerun; do not hand-edit |

## Non-goals and residual risks

- Indexing lag is unknowable from two snapshots; only visible symptoms are
  reported.
- A title containing the word “retraction” can be misclassified as a retraction
  when no explicit status exists. The result keeps `status_raw` and the change is
  reviewable; this is a known heuristic risk.
- A preprint and a published version with different titles and different authors
  will not be linked. The Skill reports two works rather than guessing.
- No live service, scheduler, email, webhook or credential is involved.
