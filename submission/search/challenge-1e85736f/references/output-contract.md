# Output contract: latest literature tracking

`/app/output/result.json` always contains the fields below. Extra fields are
allowed.

## Top level

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | From the input; `unknown-case` if absent |
| `challenge_id` | string | `challenge-1e85736f` |
| `skill_version` | string | `2.0.0` |
| `status` | `ok`/`partial`/`empty`/`error` | See status rules |
| `output_contract` | any | Verbatim `case.json.output_contract` |
| `summary` | string | Counts and main caveats |
| `subscription` | object | Normalised subscription |
| `window` | object | `start`, `end`, `timezone`, `boundary_rule`, `provided`, `valid`, precision |
| `snapshots` | object | Source shape, previous/current `provided` presence flags, record counts, SHA-256, metadata |
| `counts` | object | See counts |
| `changes` | array | One entry per work cluster |
| `new_records` | array of work keys | `change_type == new` |
| `updated_records` | array | `change_type == updated` |
| `retracted_records` | array | `change_type == retracted` |
| `unchanged_records` | array | `change_type == unchanged` |
| `absent_records` | array | `change_type == absent` (not retractions) |
| `version_chains` | array | Multi-record/preprint→published→correction chains |
| `duplicates` | array | Works with more than one current record |
| `alerts` | object | Policy, `to_send`, `suppressed`, counts |
| `delivery_state` | object | Delivered ids and recent alert count that were read |
| `evidence` | array | Claim / source / locator per change and alert; change items include exact record-level provenance |
| `uncertainty` | array of strings | Honest limits |
| `missing` | array of strings | Missing fields, snapshots, window |
| `sources` | array | Input path, SHA-256, status |
| `artifacts` | array | Output path, kind, SHA-256 |
| `task_brief` | string | First 800 chars of task.md |
| `task_sha256` | string | Hash of task.md |
| `input_sha256` | string | Hash of case.json |
| `idempotency_key` | string | Hash of input + task + subscription |
| `parameters` | object | Timezone, boundary rule, key order, thresholds |
| `notes` | string | Contract alias for `summary` |
| `change_records` | array | Run timestamp, action, version, detail |
| `contract_compliance` | object | `present`, `filled`, `unmapped` |
| `validation` | object | Internal self-check |

## `counts`

`previous_records`, `current_records`, `records_total`, `input_records`,
`unique_works_previous`, `unique_works_current`, `new`, `updated`, `retracted`,
`unchanged`, `absent`, `version_chains`, `alerts_to_send`, `alerts_suppressed`,
`undated_changes`, `outside_window_changes`.

`new + updated + retracted + unchanged + absent == len(changes)`.

## `changes[*]`

| Field | Meaning |
|---|---|
| `work_key` | Stable key (arXiv root > earliest DOI > PMID > title hash) |
| `change_type` | `new`/`updated`/`retracted`/`unchanged`/`absent` |
| `change_subtype` | `new_publication`, `newly_indexed_old`, `preprint_to_published`, `new_version`, `correction_or_erratum`, `metadata_update`, `retraction`, or `""` |
| `changed_fields` | Field names whose normalised value differs |
| `severity` | `critical`/`high`/`medium` |
| `previous_record_id`, `current_record_id` | Representatives |
| `previous_record_ids`, `current_record_ids` | All cluster members on each side |
| `title`, `doi` | Display values from the representative |
| `event_date` | ISO-8601 with offset, `null` if undated |
| `event_field` | `update:updated_at`, `entry:added_at`, `publication:publication_date` |
| `in_window` | `true`/`false`/`null` (undated) |
| `date_missing` | Boolean |
| `key_derivation` | `stable_key`, `previous_keys`, `current_keys`, `matched_by` |
| `signatures` | Previous/current content hashes |
| `snapshot_indices` | Indices in each input snapshot |
| `alert_id` | Present when the change was evaluated for alerting |

## `alerts`

```
{
  "policy": {...},
  "to_send": [{
    "alert_id", "work_key", "change_type", "change_subtype", "severity",
    "title", "event_date", "reason", "doi", "evidence_locator", "channels"
  }],
  "suppressed": [{
    "alert_id", "work_key", "change_type", "change_subtype", "title",
    "event_date", "reason", "detail"
  }],
  "counts": {"candidates", "to_send", "suppressed", "by_reason"}
}
```

Allowed `reason` values: `missing_event_date`, `outside_window`,
`newly_indexed_old_literature`, `already_delivered`, `insufficient_metadata`,
`version_updates_disabled`, `cooldown`, `budget_exceeded`.

## `evidence[*]`

Change evidence has `kind="change"`, `work_key`, `claim`, `source`, `locator`
and `records`. `records` covers every previous/current member exactly once. Each
entry includes `record_id`, `snapshot`, `snapshot_index`, `title`, optional
`source`/`source_field` and `url`, normalized `identifiers` (`doi`, `arxiv_id`,
`pmid`), and `status` (`field`, `raw`, `normalized`). Its `dates.entry`,
`dates.update` and `dates.publication` objects each contain the original `field`,
unmodified JSON `raw` value, and timezone-aware `parsed` ISO value (empty when
unparseable). Alert and suppressed-alert evidence use `kind="alert"` and
`kind="suppressed_alert"` respectively and include `alert_id` and `work_key`.

## `window`

`label`, `start_raw`, `end_raw`, `start`, `end`, `timezone`,
`timezone_requested`, `timezone_warning`, `boundary_rule`, `start_precision`,
`end_precision`, `provided`, `valid`.

`boundary_rule` is always `[start, end)`. `start`/`end` are ISO-8601 with an
offset. `start_raw`/`end_raw` preserve exactly what the case supplied.

## `version_chains[*]`

```
{
  "work_key": "...",
  "records": [{"record_id","snapshot","role","status","doi","arxiv_id","version","date"}],
  "transitions": [{"from","to","type"}]
}
```

## Status rules

| Status | Condition |
|---|---|
| `ok` | both snapshots, valid window, no undated changes, no timezone fallback |
| `partial` | non-empty but no previous snapshot, current snapshot missing (not explicitly empty), no window, undated change, timezone fallback, or invalid window |
| `empty` | zero records in both snapshots |
| `error` | case missing/unparseable |

## Invariants checked by `validate.py`

1. `case_id` matches.
2. Every record in both snapshots appears in exactly one change.
3. No unknown record id appears.
4. Change counts match the list and sum to its length.
5. Change types are in the allowed vocabulary.
6. `absent` is never listed as `retracted`.
7. Alert ids are unique; `to_send` respects `max_alerts_per_window`.
8. Every alert points to an existing work and an alertable change type.
9. Every suppressed alert has a reason.
10. Version chains point to existing works.
11. The window timezone and half-open rule are preserved.
12. Every change DOI exists in the input.
13. `output_contract` is preserved verbatim.
14. Source and artifact hashes match.
15. Every change has exactly one replay-evidence item covering all and only its
    member records; evidence indices, identifiers and raw/parsed dates match the
    normalized input.
16. A missing current snapshot cannot yield `status=ok`; an explicitly empty
    current snapshot is distinguished by `snapshots.current.provided=true`.
17. An invalid input window is echoed with `valid=false` and has no sent alerts;
    it is a partial run, not a validator structural failure.

## Contract adapter

Recognised contract keys map to: `new_records`, `updated_records`,
`retracted_records`, `unchanged_records`, `absent_records`, `alerts`, `window`,
`subscription`, `version_chains`, `duplicates`, `changes`, `evidence`,
`missing`, `uncertainty`, `counts`, `sources`, `artifacts`, `notes`.

Additional contractual keys receive non-null semantic defaults recorded in
`contract_compliance.synthesized` (`unmapped: []`). Unified outer fields
(`case_id`, `result`, `evidence`, `status`, `uncertainties`) plus `candidates`,
`reference_graph`, `query_workflow`, `local_documents`, and `local_import_state`
are always populated. The contract object itself is echoed byte-for-byte.
