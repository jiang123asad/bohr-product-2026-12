---
name: literature-increment-tracking
description: Run a reproducible literature subscription; compare a previous and a current snapshot (or one windowed snapshot), classify each work as new, updated, retracted, unchanged or absent, build preprint -> published -> correction version chains, filter false "new" items such as newly indexed old papers, and produce deduplicated, suppressible alerts with replayable evidence. Use for 最新文献发现与追踪, 文献订阅, 增量检索, 版本更新, 撤稿提醒, alert digest, snapshot diff, or idempotent rerun of a literature watch. Do not use it to call live APIs or to read full texts.
---

# Latest literature discovery and tracking

A one-off topic search is not a tracking system. This Skill implements the
incremental loop: subscription → time window → previous/current snapshot diff →
new/updated/retracted classification → version chain → alert suppression →
replayable evidence. It is deliberately strict about what counts as “new”.

## When to use

Use when the case contains:

- a `subscription` (topic, queries, sources, timezone, schedule, limits), and
- a `previous_snapshot` plus a `current_snapshot`, a `snapshots` pair, or one
  current snapshot with a window and an optional prior state.

Typical requests: “what is new this month”, “track this topic weekly”, “diff
these two exports”, “merge the preprint and the published version”, “did anything
get retracted”, “why did I get this alert”, “rerun without sending duplicates”.

Do **not** use for:

- live querying/scheduling against APIs (the scheduler is outside this Skill);
- relevance screening of a candidate list (separate Skill);
- full-text reading or writing a review;
- measuring coverage against a frozen reference set (coverage/omission Skill).

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | case id, subscription, window, previous/current snapshots, optional delivery state, optional `output_contract` |
| `/input/task.md` | no | instructions; read, hashed, summarised in `task_brief`; never used to invent records |
| `--state PATH` | no | previous `result.json` or a delivery-state JSON; used only to suppress already delivered alerts |

Schema variability handled by the script:

- **Snapshots**: `previous_snapshot`/`current_snapshot`, `previous_records`/
  `current_records`, `snapshot_previous`/`snapshot_current`, `snapshots:
  {previous,current}`, `snapshots: [prev,cur]`, two top-level lists, or a single
  `records` list with a `snapshot` tag per record.
- **Snapshot wrappers**: a bare list, or a dict with `records`/`items`/`results`/
  `papers`/`data` plus `retrieved_at`, `query`, `source`.
- **Window**: `window {start,end,timezone}`, `time_window`, `date_range`,
  `window_start`/`window_end`, or the same keys inside `subscription`.
- **Dates**: `added_at`/`indexed_date`/`created_at`/`entry_date` (indexing),
  `updated_at`/`update_date` (change event), `publication_date`/`published`/
  `issued`/`date` (publication).
- **Identity**: `doi`, `arxiv_id`, `pmid`, plus `is_version_of`, `predecessor`,
  `updates`, `relations` and similar relation fields.
- **Status**: `status`, `publication_status`, `record_status`, `update_type`,
  `retracted`/`is_retracted`, and text cues (`retracted`, `correction`,
  `erratum`, `expression of concern`, `撤稿`).

## Outputs

| File | Purpose |
|---|---|
| `/app/output/result.json` | full result: subscription, window, snapshot hashes, every change, version chains, alerts to send, suppressed alerts with reasons, evidence, uncertainty, contract echo |
| `/app/output/changes.csv` | one row per work: change type, subtype, event date, window flag, changed fields, alert id |
| `/app/output/digest.md` | human-readable counts, change table, alert table, suppression table, limits |
| `/app/output/validation.json` | independent report from `validate.py --report` |

The result always includes `case_id`, `challenge_id`, `status`,
`output_contract`, `summary`, `counts`, `changes`, `new_records`,
`updated_records`, `retracted_records`, `unchanged_records`, `absent_records`,
`version_chains`, `duplicates`, `alerts`, `evidence`, `uncertainty`, `missing`,
`sources`, `artifacts`, `change_records`, `validation`.

## Workflow

```bash
# Installed path: /skills/weekly-skill
# The commands below use the installed path directly.
```

### 1. Produce the incremental result

```bash
python "/skills/weekly-skill/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

For an idempotent replay where the previous run already delivered alerts:

```bash
python "/skills/weekly-skill/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --state /app/work/delivery_state.json
```

`--state` may point at a previous `result.json` (its `alerts.to_send[*].alert_id`
values are treated as delivered) or at a JSON object with
`delivered_alert_ids` and `recent_alerts`. The current run never mutates the
state file.

### 2. Inspect the diff before trusting the digest

Read `/app/output/digest.md` and check, in this order:

1. **Window**: `start`, `end`, `timezone`, `boundary_rule` are the ones the user
   asked for. The interval is half-open: `start <= t < end`.
2. **False new items**: `change_subtype=newly_indexed_old` are old papers that
   were only indexed in this window. They are suppressed by default.
3. **Undated items**: `date_missing=true` changes are never alerted; they are
   listed in `missing` and `uncertainty`.
4. **Retraction vs absence**: a work that disappeared from the current snapshot
   is `absent`, not `retracted`. Only an explicit retraction status/flag in the
   current snapshot yields `retracted`.
5. **Version chain**: `version_chains` shows preprint → published → correction /
   retraction transitions with record ids and dates.
6. **Suppression**: each suppressed alert has a machine-readable reason. If a
   suppression looks wrong, change the subscription rule (for example
   `include_newly_indexed_old`), rerun, and record the change.

The agent may add a manual note in `/app/work/review_notes.json`; it must not
hand-edit `result.json` without recording a `change_records` entry, because
`validate.py` checks the original snapshot records and hashes.

### 3. Validate

```bash
python "/skills/weekly-skill/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit code 0 = no structural errors. It checks record coverage, change counts,
change-type vocabulary, absence-vs-retraction, alert references and budget,
window echo, DOI provenance, contract preservation and hashes. For every change
it also verifies exact member coverage plus record indices, identifiers, and
raw/parsed entry, update and publication dates in `evidence`. An invalid input
window is accepted as a structurally valid `partial` result only when echoed as
invalid and no alerts are sent.

### 4. Self-test

```bash
python "/skills/weekly-skill/scripts/selftest.py"
```

The test is synthetic and does not touch `/app/output`. It covers timezone
boundaries, retraction vs absence, preprint → published, newly indexed old
papers, missing dates, cooldown, budget, delivery-state replay and determinism.
Additional regressions distinguish publication/entry/update dates, reject future
“old” papers, exercise unambiguous and ambiguous title relations, conflicting
identifiers, raw source evidence, missing vs explicitly empty current snapshots,
and invalid-window validation. Subprocesses disable bytecode writes.

## Method and rubric

### 1. Stable identity keys

A work gets one `work_key`, stable across snapshots and versions. Preference
order:

1. `arxiv:<id>` when the chain has a preprint root (arXiv id) — this survives the
   preprint → published transition;
2. `doi:<earliest DOI>` — the DOI of the earliest version by event date;
3. `pmid:<id>`;
4. `title:<sha256(title_key|first_author|year)[:16]>`.

Per record, the keys are `doi:`, `arxiv:`, `pmid:` and
`title:<title_key>|<first_author>|<year>`. Records are unioned by:

- exact identifier (DOI, arXiv with `vN` stripped, PMID);
- explicit version relations (`is_version_of`, `predecessor`, `updates`, …)
  resolved against the other snapshot's identifiers;
- cross-snapshot fuzzy title matching: similarity ≥ 0.95, same first-author last
  name (when both present), year difference ≤ 2.

Two records inside the same snapshot are never merged by fuzzy title alone.
An exact normalized title+author+year fallback may collapse apparent duplicates
only when their persistent identifiers do not conflict; different DOI/arXiv/PMID
values keep the clusters separate. Explicit title-valued relations are followed
only when the title resolves to one unambiguous target cluster.

### 2. Change classification

| Type | Condition | Subtype |
|---|---|---|
| `new` | no previous cluster, current cluster present | `new_publication` or `newly_indexed_old` |
| `updated` | both sides present, content signature differs | `preprint_to_published`, `new_version`, `correction_or_erratum`, `metadata_update` |
| `retracted` | both sides present, current status is `retracted`, previous was not | `retraction` |
| `unchanged` | both sides present, signature identical | — |
| `absent` | previous cluster present, current cluster absent | — (never `retraction`) |

The signature is a hash of title key, DOI, arXiv id, PMID, version, status,
abstract hash, normalised venue and publication type. Dates are excluded, so a
re-indexing that changes only `added_at` does not create a fake “updated”.

`newly_indexed_old`: the record's publication date is strictly before
`window.start` while its actual entry/index date is inside the window. The
generic `event_date` (which may be `updated_at`) is not a substitute for the
entry date, and a publication at/after the window end is not “old”. This is new
to the index, not new science. It is reported as a change but suppressed from
alerts unless the subscription sets `include_newly_indexed_old=true`.

### 3. Timezone-safe windows

- Interval is `[start, end)`; `end` is exclusive.
- A naive timestamp is interpreted in the window timezone (default UTC). An
  explicit `Z`/offset is converted to the window timezone before comparison.
- `window.start`/`window.end` are echoed as ISO-8601 with offset; the original
  strings remain in `start_raw`/`end_raw`.
- `event_date` uses, in order: `updated_at`/`update_date` (for a change event),
  `added_at`/`indexed_date`/`created_at`/`entry_date`, then
  `publication_date`/`date`/`year`.
- A record exactly at `start` is inside; a record exactly at `end` is outside.
- A missing or invalid timezone falls back to UTC with an explicit
  `timezone_warning`; the result becomes `partial`.
- No window supplied means every dated change is in scope, but this is flagged
  in `uncertainty` and forces `partial`.

### 4. Alert policy

Only `new`, `updated` and `retracted` are alertable. Suppression rules, applied
in this order, each with a machine-readable `reason`:

| Order | Reason | Condition |
|---:|---|---|
| 1 | `missing_event_date` | no usable date; cannot place the change in a window |
| 2 | `outside_window` | event date before `start` or at/after `end` |
| 3 | `newly_indexed_old_literature` | indexed now, published before the window |
| 4 | `already_delivered` | `alert_id` in delivery state |
| 5 | `insufficient_metadata` | no title |
| 6 | `version_updates_disabled` | `updated` and `notify_version_updates=false` |
| 7 | `cooldown` | same `work_key` alerted within `cooldown_days`, unless severity is critical/high |
| 8 | `budget_exceeded` | more candidates than `max_alerts_per_window` |

Severity: `retracted` = critical; correction/erratum = high; new/updated =
medium. Sort order: severity, newest event date, work key. Retractions and
corrections override cooldown.

`alert_id = sha256(work_key|change_type|subtype|current_signature|window_start|
window_end)[:20]`. It is stable across reruns, so a downstream sender can
deduplicate even without `--state`.

### 5. Version chains

For each cluster with at least two records or a version transition, the chain
lists role (`preprint`, `published`, `correction`, `retraction`, `other`),
snapshot, DOI, arXiv id, version and date, plus transitions:
`preprint_to_published`, `new_version`, `correction_or_erratum`, `retraction`.
The chain is evidence, not a claim that the publisher's version of record was
retrieved.

### 6. Status rules

| Status | Condition |
|---|---|
| `ok` | both snapshots present, valid window, no undated change, no timezone fallback |
| `partial` | non-empty, but one of: no previous snapshot, current snapshot missing (not explicitly empty), no window, undated change, timezone fallback, invalid window |
| `empty` | zero records in both snapshots |
| `error` | `case.json` missing/unparseable |

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing | `status=error`, `missing` includes the path, no records invented. |
| Previous snapshot missing | Every current work is `new`; `status=partial`; `missing` says the baseline is absent. Do not claim “new this week” without that caveat. |
| Current snapshot missing | All previous works are `absent`; no alerts; `status=partial`, `snapshots.current.provided=false`, and `missing` includes the current snapshot. An explicitly empty current list is not treated as missing. |
| Empty snapshots | `status=empty`; counts zero; no alerts. |
| Record with no date | Kept as a change, `date_missing=true`, suppressed as `missing_event_date`, listed in `missing`. |
| Naive timestamp | Interpreted in the window timezone; the window echo shows the offset. |
| Unknown timezone | UTC fallback, `timezone_warning`, `status=partial`. |
| Duplicate id in one snapshot | Suffixed `#2`; both rows kept; the duplicate is visible. |
| Preprint + published in one snapshot | Merged into one work by DOI/arXiv/title+author; one representative; `duplicates` lists both current record ids. |
| Retraction notice with same DOI | Status `retracted`, change type `retracted`, critical alert. |
| Paper disappears from current | `absent`, not retracted; no alert. |
| State file missing/corrupt | Treated as empty state; the run still succeeds, with a warning in `uncertainty`. |
| `output_contract` unknown keys | Echoed verbatim; recognised keys filled; unknown keys `null` + `unmapped`. |

## Limits

- This Skill does **not** query databases. It only compares the snapshots the
  caller supplies. A missing record means “not in this snapshot”, not “not in
  the literature”.
- Indexing lag cannot be removed; it can only be made visible (`newly_indexed_
  old`, `outside_window`, `missing_event_date`).
- Version linking is identifier- and title-based. It does not read the
  publisher's version-of-record metadata or retraction watch lists.
- Status detection is heuristic when the input has no explicit status: a title
  containing “retraction” can be misread. Such cases are flagged for review in
  the references, not silently trusted.
- Alerts are a deterministic digest, not a delivery service. No email, webhook,
  cron or credential is included.
- No claim of global novelty or complete coverage; no official score.

## Minimal example (synthetic, not a formal case answer)

```bash
python "/skills/weekly-skill/scripts/run.py" \
  --input "/skills/weekly-skill/examples/mini_case.json" \
  --task "/skills/weekly-skill/examples/none.md" \
  --out /tmp/tracking_mini
python "/skills/weekly-skill/scripts/validate.py" \
  --input "/skills/weekly-skill/examples/mini_case.json" \
  --result /tmp/tracking_mini/result.json
```

The synthetic case has 5 previous and 11 current records in the Asia/Shanghai
window `2026-03-01..2026-04-01`. Expected: 6 new, 2 updated, 1 retracted, 1
unchanged, 1 absent; 5 alerts to send; 4 suppressed (missing date, outside
window ×2, newly indexed old); a preprint → published chain; and a record at
`2026-02-28T16:30Z` correctly inside the window while one at
`2026-03-31T16:00Z` is exactly at the exclusive end. See `examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py            snapshot diff, version chains, alerts, artifacts
scripts/validate.py       independent structural checks
scripts/selftest.py       synthetic end-to-end test
references/method.md      identity, window, change and alert rules
references/output-contract.md
references/failure-modes.md
examples/mini_case.json   synthetic input
examples/expected.md      synthetic expected output
```

Version 1.1.0. Python 3.10+; standard library only (`zoneinfo` uses the system
tz database or the `tzdata` package; an explicit UTC fallback is reported).
