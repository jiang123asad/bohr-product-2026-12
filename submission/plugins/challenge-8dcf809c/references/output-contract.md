# Shared Screening Desk — output contract

`/app/output/result.json` is the machine-readable contract result. Companion
outputs: `plugin_report.json`, `artifacts/final_decisions.json`,
`artifacts/conflict_worksheet.md`, `artifacts/conflicts.csv`,
`artifacts/screening_report.md`, `artifacts/screening_report.json`,
`artifacts/audit.preview.jsonl`, and in write mode
`<workspace>/audit/audit-log.jsonl`.

## Top level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from `case.json`; `"unknown"` only when absent |
| `challenge_id` | string | exactly `challenge-8dcf809c` |
| `status` | enum | `ok`, `partial`, `empty`, `error` |
| `output_contract` | object/null | verbatim copy of `case.json.output_contract` |
| `summary` | string | non-empty; counts and remaining review work |
| `plugin` | object | `{id, version, protocol, dry_run}` matching `plugin/manifest.json` |
| `actor` | object | `{id, name, role, capabilities, allowed_actions}` |
| `group` | object | id, title, members, queue version/fingerprint, policy |
| `counts` | object | record/decision/stale/privacy counts |
| `decisions` | array | one entry per queue record |
| `conflicts` | array | subset with `status: conflict` |
| `needs_votes` | array | subset with `status: needs_votes` |
| `quarantined_votes` | array | rejected votes/files with reasons |
| `agreement` | object | pairwise observed agreement and kappa |
| `audit` | object | log path, appended, events, chain head, integrity, preview |
| `privacy` | object | withheld notes, redactions, checks |
| `permissions` | object | declared/used/denied, network, scope, host_used |
| `issues` | array | conflict/quorum/stale/privacy/audit findings |
| `actions` | array | ordered actions with permission and dry-run flag |
| `artifacts` | array | written files with path, kind, sha256, bytes, plugin_path, written |
| `evidence` | array | claim/source/locator/quote for conflicts/adjudications |
| `uncertainty` | array | strings |
| `missing` | array | missing abstract/doi/rationale |
| `sources` | array | `{path, role, sha256, status}` |
| `change_records` | array | run/merge/audit changes |
| `validation` | object | `{ok, errors, warnings, checks}` |
| `error` | object/null | structured plugin error when status is error |
| `contract_compliance` | object | present/preserved/mapped/unmapped/values |

## `decisions[]`

```json
{
  "record_id": "R003",
  "title": "Greenspace exposure and birth outcomes",
  "year": "2019",
  "doi": "10.0000/synthetic.r003",
  "abstract_excerpt": "…400 characters…",
  "status": "conflict | consensus | adjudicated | needs_votes",
  "final_decision": "include | exclude | maybe | null",
  "decided_by": "consensus | <adjudicator id> | null",
  "decided_at": "ISO-8601 or null",
  "requires_full_text": false,
  "needs_discussion": true,
  "votes": [
    {
      "member_id": "alice",
      "decision": "include",
      "reason_code": "POP",
      "rationale": "shared rationale",
      "confidence": 0.64,
      "at": "2026-12-05T08:14:00Z",
      "stale": false,
      "stale_reason": null,
      "private_note_withheld": true
    }
  ],
  "stale_votes": ["bob"],
  "adjudication": {
    "record_id": "R003",
    "decision": "include",
    "rationale": "…",
    "at": "…",
    "adjudicator": "chen",
    "source": "adjudication.json",
    "secret_redacted": false
  },
  "notes": ["…"]
}
```

Invariants:

- one decision per queue record, no duplicates;
- `status` is one of the four values;
- `conflict` and `needs_votes` have `final_decision: null`;
- `consensus` and `adjudicated` have a non-null final decision;
- no vote object contains `private_note` content; only
  `private_note_withheld: true/false`;
- `stale_votes` names members whose votes were excluded.

## `counts`

| Field | Meaning |
|---|---|
| `records` | queue records |
| `consensus` | decisions with status consensus |
| `conflict` | decisions with status conflict |
| `adjudicated` | decisions with status adjudicated |
| `needs_votes` | decisions with status needs_votes |
| `effective_min_votes` | clamped policy quorum |
| `records_with_any_current_vote` | records with at least one non-stale vote |
| `stale_votes` | vote entries excluded by queue version/fingerprint |
| `quarantined_votes` | vote entries/files rejected |
| `private_notes_withheld` | private notes seen and discarded |
| `secret_redactions` | credential-pattern hits in shared rationales |

Invariant: `consensus + conflict + adjudicated + needs_votes == records`.

## `agreement`

```json
{
  "pairwise": [
    {"member_a": "alice", "member_b": "bob", "common_records": 6,
     "observed_agreement": 0.5, "kappa": 0.143, "note": "descriptive only, …"}
  ],
  "records_with_two_or_more_votes": 6,
  "unanimous_among_those": 3,
  "percent_unanimous": 0.5,
  "note": "Descriptive only. …"
}
```

`kappa` may be `null`; the note explains why. The plugin never labels kappa as
accuracy.

## `audit`

| Field | Meaning |
|---|---|
| `log_path` | relative path, default `audit/audit-log.jsonl` |
| `dry_run` | whether this run wrote |
| `appended` | true only in write mode after a successful append |
| `events_this_run` | number of events generated |
| `chain_head` | hash after this run's events |
| `chain_head_after` | same as `chain_head` (kept for clarity) |
| `integrity` | `{ok, checked_events, error}` for the pre-run log |
| `preview` | the generated events (also in `audit.preview.jsonl`) |

Each event has `seq`, `at`, `actor`, `role`, `action`, `target`, `detail`,
`prev_hash`, `hash`. The hash formula is in `references/method.md`.

## `privacy`

| Field | Meaning |
|---|---|
| `private_notes_withheld` | count of non-empty `private_note` fields |
| `private_note_fields_exported` | always 0 |
| `secrets_redacted` | count of credential patterns redacted |
| `absolute_paths_in_output` | count of workspace paths replaced |
| `workspace_confined` | all reads stayed under the workspace |
| `network_used` | always false |
| `checks` | `private_note_not_exported`, `canary_absent`, `credentials_absent` |

Invariant: no private-note text, canary, credential or absolute user path appears
in any artifact or in `result.json`.

## `permissions`

`declared` is `["files.read", "files.write", "audit.append"]`. `used` is a subset:

- `files.read` when any file was read;
- `files.write` when `output/` artifacts were written;
- `audit.append` when the audit log was appended.

Dry-run must have `used == ["files.read"]`. `network` is false. `host_used`
records the adapter's `/app/output` writes separately.

## `validation`

```json
{
  "ok": true,
  "errors": [],
  "warnings": [],
  "checks": [
    {"name": "group_members_unique", "ok": true, "detail": "4 members"},
    {"name": "private_notes_not_exported", "ok": true, "detail": "policy never_export"},
    {"name": "audit_chain_ok", "ok": true, "detail": "0 events before run"}
  ]
}
```

`status: partial` with `validation.ok: true` is normal: the merge is structurally
sound but has conflicts to discuss. `status: error` normally has
`validation.ok: false`.

## `contract_compliance`

If `case.json.output_contract` is an object:

- if it has a `required` list, each named field is mapped to a result field;
- otherwise each key is treated as a result field name (`format` excluded);
- unknown names get `null` and are listed in `unmapped`;
- `required` and `format` are echoed for traceability.

Recognised aliases: `decisions`, `conflicts`, `needs_votes`, `audit`, `counts`,
`agreement`, `final_decisions`, `conflict_worksheet`, `status`, `summary`.

## Artifact invariants

- `final_decisions.json` covers every queue record exactly once.
- `conflict_worksheet.md` mentions every conflict record and no private note.
- `conflicts.csv` has one row per conflict.
- `screening_report.md` and `.json` are generated from the same run.
- `audit.preview.jsonl` is a valid chain starting at the pre-run head.
- Every artifact's SHA-256 matches `result.artifacts[].sha256` when written.
- No artifact contains a private note, credential, canary or absolute workspace
  path.

## Explicit non-claims

- No official score, benchmark or human review is represented.
- No record, vote, decision, rationale or adjudication is invented.
- `status: ok` means the merge has no unresolved conflict/quorum/privacy item; it
  does not mean the screening itself is correct.
- Kappa is descriptive, not a measure of screening accuracy.
