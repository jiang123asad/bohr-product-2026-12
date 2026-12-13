# Method: incremental literature tracking

This is the normative rule set behind `scripts/run.py`. It defines what “new”
means, how versions are linked, how windows are compared, and why an alert was
sent or suppressed.

## 1. Subscription

`subscription` is normalised to:

| Field | Default | Meaning |
|---|---|---|
| `name` | `untitled-subscription` | Human label |
| `topic` | `""` | Research question |
| `queries` | `[]` | `{query_id, query, sources}` |
| `sources` | `[]` | Intended databases |
| `schedule` | `""` | Cron/description; not executed |
| `timezone` | `UTC` | IANA name used for naive timestamps |
| `max_alerts_per_window` | `50` | Hard alert budget |
| `cooldown_days` | `7` | Same-work suppression window |
| `include_newly_indexed_old` | `false` | Whether old-but-late-indexed papers alert |
| `notify_version_updates` | `true` | Whether updated works alert |

The effective configuration is echoed in `result.subscription`; the result is
replayable without re-reading the original subscription.

## 2. Snapshot model

Each snapshot is a list of records plus optional metadata (`retrieved_at`,
`query`, `source`). The snapshot hash is `sha256(canonical_json(records))` and is
written to `result.snapshots.previous.sha256` / `.current.sha256`.

If only one snapshot is supplied, it is treated as **current**, and the previous
snapshot is empty. This is reported in `missing`, `uncertainty` and
`status=partial`; the Skill never silently pretends it has a baseline.

Snapshot presence is tracked separately from record count in
`snapshots.previous.provided` and `snapshots.current.provided`. If previous
records exist but no current snapshot was supplied, they are `absent`, no alerts
are sent, and the result is `partial` with `current snapshot` in `missing`. An
explicitly empty current list/dict is a provided empty retrieval, not a missing
snapshot.

If no snapshot is supplied but `records` carry a `snapshot` tag
(`previous`/`current`), the list is split by that tag.

## 3. Record normalisation

Fields are read through alias tables. The canonical record keeps, for each date,
both the raw value and the parsed aware datetime:

- `entry_date` from `added_at`, `added_date`, `indexed_date`, `indexed_at`,
  `created_at`, `created_date`, `entry_date`, `first_seen`, `date_added`,
  `import_date`;
- `update_date` from `updated_at`, `update_date`, `last_updated`,
  `modified_at`, `revised_at`;
- `publication_date` from `publication_date`, `published`, `issued`,
  `print_date`, `pub_date`, `date`, `year`.

`event_date` is the first available of `update_date`, `entry_date`,
`publication_date`. The actual field is recorded in `event_field`
(`update:updated_at`, `entry:added_at`, `publication:publication_date`).

Status values: `published`, `preprint`, `retracted`, `correction`,
`expression_of_concern`, `unknown`. `unknown` is resolved to `preprint` when
the publication type is preprint and to `published` otherwise. This fallback is
recorded in `status_raw` (empty) and is a known heuristic; explicit status is
always preferred.

Publication type values: `journal_article`, `review`, `systematic_review`,
`rct`, `preprint`, `conference_paper`, `editorial`, `other`, `unknown`. A DOI
with prefix `10.1101/`, `10.21203/`, `10.48550/` or `10.2139/` is treated as a
preprint when the type is missing.

For provenance, normalization also retains record `source`/`database`/
`provider` and `source_url`/`landing_page`/`url`/`link` when present. Structured
evidence keeps the original field names and raw values for entry, update and
publication dates alongside their parsed timezone-aware values; no source or
date is invented when absent.

## 4. Work identity

### 4.1 Per-record keys

```
doi:<normalised DOI>
arxiv:<normalised arXiv id without vN>
pmid:<digits>
title:<normalised title>|<first-author last name>|<year>
```

The title key is only a **fallback** identity. Fuzzy title similarity never
merges records inside one snapshot. An exact normalized title+author+year match
can collapse apparent same-snapshot duplicates only when their DOI/arXiv/PMID
values do not conflict; two different non-empty identifiers of the same kind
keep the records separate.

### 4.2 Clustering

1. Union all records sharing an exact identifier.
2. Union records whose explicit relation reference resolves to another record's
   identifier. References are normalised: DOI (`10.…`), arXiv (`arxiv:…` or
   `NNNN.NNNNN`), PMID (digits), or title text. A title-valued relation is used
   only when it resolves to one other work cluster; an ambiguous title shared by
   multiple clusters is left unmerged.
3. Cross-snapshot fuzzy match: title similarity ≥ 0.95, first-author last name
   equal when both exist, absolute year difference ≤ 2. This links a preprint
   to its published version when the DOI changed and no explicit relation is
   present.
4. No same-snapshot fuzzy matching. Exact title-fallback deduplication is also
   blocked by conflicting same-kind persistent identifiers; two papers on the
   same topic therefore remain separate unless trustworthy evidence links them.

### 4.3 Stable work key

One key per cluster, chosen in this order:

1. `arxiv:<id>` when the cluster contains a preprint root with an arXiv id;
2. `doi:<DOI of the earliest version by event date>`;
3. `pmid:<id>`;
4. `title:<sha256(title|first_author|year)[:16]>`.

This key survives `preprint → published` (arXiv root) and `published → erratum`
(DOI root). If a work has no persistent identifier, the title key is explicitly
labelled as a fallback and may change if the title changes; this is listed in
`uncertainty`.

### 4.4 Representative

For each side (previous/current), one representative is selected by:

1. status priority: retracted > correction > expression_of_concern > published >
   preprint > unknown;
2. publication type: journal article/review before preprint;
3. latest event date;
4. most complete metadata;
5. record id.

Using the retraction/correction record as representative is deliberate: the
change detector must see the status event even when the original article row is
also present.

## 5. Change classification

`signature` = SHA-256 of:

```
title_key, doi, arxiv_id, pmid, version, status,
abstract_sha, normalised venue, publication_type
```

Dates are excluded, so re-indexing a record does not create an `updated`.

| Previous | Current | Result |
|---|---|---|
| absent | present, status not retracted | `new` |
| absent | present, status retracted | `retracted` |
| present | absent | `absent` |
| present | present, current status retracted, previous not | `retracted` |
| present | present, signatures differ | `updated` |
| present | present, signatures equal | `unchanged` |

`updated` subtypes:

- `preprint_to_published` — previous representative is a preprint, current is not;
- `new_version` — version string changed;
- `correction_or_erratum` — current status is correction/expression of concern;
- `metadata_update` — anything else.

`new` subtypes:

- `newly_indexed_old` — publication date is strictly before `window.start` and
  the actual `entry_date` is inside the window. This test does not use
  `event_date`, because that may be an `updated_at` value. Publication at/after
  the window end does not qualify as old;
- `new_publication` — otherwise (including missing publication date).

`absent` is never retraction. A disappearing record can be a database outage, a
deletion, a scope change or a metadata merge; the Skill reports exactly that and
does not alert.

## 6. Window arithmetic

```
start <= event_date < end
```

- `start`/`end` are parsed with `datetime.fromisoformat` after `Z → +00:00`,
  common date formats, and Chinese `YYYY年M月D日` forms.
- Naive datetimes are attached to the window timezone; aware datetimes are
  converted to it.
- A year-only date becomes `YYYY-01-01T00:00:00` in the window timezone with
  `precision=year`; this is a coarse placement, recorded in
  `start_precision`/`end_precision` and `event_precision`.
- `end` is exclusive. A record at `end` is outside; a record at `start` is
  inside.
- An invalid or unavailable IANA zone falls back to UTC and adds
  `timezone_warning`; the result becomes `partial`.
- If `end <= start`, the window is invalid; `status=partial`, no alert is sent
  as “in window”.

## 7. Alert rules

Candidates are changes of type `new`, `updated`, `retracted`. Suppression is
ordered; the first matching rule wins:

1. `missing_event_date` — `event_date is null`.
2. `outside_window` — `in_window is false`.
3. `newly_indexed_old_literature` — subtype `newly_indexed_old` and
   `include_newly_indexed_old=false`.
4. `already_delivered` — `alert_id` in delivery state.
5. `insufficient_metadata` — empty title.
6. `version_updates_disabled` — `updated` and `notify_version_updates=false`.
7. `cooldown` — same `work_key` in `recent_alerts` with `|event_date - at| <=
   cooldown_days`, unless severity is critical/high.
8. `budget_exceeded` — candidate index ≥ `max_alerts_per_window` after sorting.

Sorting: severity (`critical`, `high`, `medium`, `low`), then newest event date,
then `work_key`. A retraction always outranks a new paper in the same window.

### Alert id

```
alert_id = sha256(work_key | change_type | change_subtype |
                  current_signature | window_start | window_end)[:20]
```

Stable across reruns and independent of wall-clock time. If the same work gets a
new change in a later window, the signature or window changes and a new alert id
is produced. Re-running the same case produces the same ids, so a sender can
deduplicate without reading the previous result.

### Delivery state

`--state` accepts:

- a previous `result.json`: every `alerts.to_send[*].alert_id` becomes delivered;
- a JSON object `{delivered_alert_ids: [...], recent_alerts: [{alert_id,
  work_key, at}]}`.

`case.delivery_state` and `case.previous_alerts` are merged with the file. State
is read-only; the Skill never writes it.

## 8. Version chains

Each chain lists records ordered by role then date, with:

- `role`: preprint, published, correction, retraction, other;
- `snapshot`, `record_id`, `status`, `doi`, `arxiv_id`, `version`, `date`;
- `transitions`: `preprint_to_published`, `new_version`,
  `correction_or_erratum`, `retraction`, or `<role>_to_<role>`.

A chain is emitted when it has at least two records and either two roles or a
`new_version` transition. A single published record is not a chain.

## 9. Determinism and idempotency

- Changes are sorted by `change_type`, then `work_key`.
- Alerts are sorted by severity, event date, work key.
- Suppressed alerts are sorted by reason, work key.
- JSON is `ensure_ascii=False`, 2-space indent.
- `result.idempotency_key` hashes the input file, task file and subscription.
- The only wall-clock values are `change_records[*].at` and
  `validation.checked_at`; they are metadata, not data.
- Running twice on the same input produces identical changes, alert ids,
  counts and artifact bytes.

## 10. Replay

Every change contains:

```
key_derivation: {stable_key, previous_keys, current_keys, matched_by}
signatures: {previous, current}
snapshot_indices: {previous: [...], current: [...]}
event_date, event_field, in_window, date_missing
```

Together with `snapshots.previous.sha256` and `snapshots.current.sha256`, a
reviewer can recompute the diff: find the record indices, recompute the
signature, compare the key sets, and reproduce the classification. The
`evidence` array provides one claim/locator per change and per alert. Every
`kind=change` item additionally has `work_key` and a `records` array covering
exactly the change members. Each record entry contains `record_id`, snapshot and
index, title, optional source/url, normalized identifiers, status field/raw/
normalized values, and `{field, raw, parsed}` for entry, update and publication
dates. `validate.py` independently compares those values with the input records.

## 11. Non-goals

- No live retrieval, scheduling, email or webhook.
- No relevance ranking; “new” is temporal, not “important”.
- No claim that a preprint is the version of record.
- No claim that an absent record was retracted.
- No claim of global novelty or complete source coverage.
