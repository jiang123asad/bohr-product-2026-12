# Shared Screening Desk — method and decision rules

This document is the reference for `plugin/screening_desk.py`. It states the
actual rules and thresholds. If code and document disagree, the code is the
implementation and the disagreement is a bug.

## 1. Pipeline

```
group.json + queue/records.json + votes/*.json + optional adjudication.json
  -> sandbox reads (workspace-confined, extension-confined, secret-file refusal)
  -> role/capability check for the requesting actor
  -> vote loading (member check, decision check, record check, queue-version check)
  -> per-record merge (consensus / conflict / adjudicated / needs_votes)
  -> agreement statistics
  -> privacy checks (private notes, credentials, local paths, canary)
  -> artifact generation (final decisions, worksheet, CSV, reports)
  -> audit chain verification + append (write mode) or preview (dry-run)
  -> independent validator
```

No network module is imported. No server is required. Files are handed off in a
shared workspace or copied between machines.

## 2. Roles and capabilities

| Role | Capabilities | Notes |
|---|---|---|
| `owner` | `read`, `merge`, `adjudicate`, `write_audit`, `manage` | group librarian; can also vote |
| `adjudicator` | `read`, `merge`, `adjudicate`, `write_audit` | resolves conflicts; cannot see private notes |
| `screener` | `read`, `vote` | can submit only their own vote file |
| `observer` | `read` | cannot vote or merge |

The actor is `request.actor_id` (the host adapter passes `case.actor_id`). Missing
actor → `actor_required`; unknown member → `unknown_actor`; insufficient
capability → `permission_denied`, before vote files are loaded. A screener
running a merge sees no votes and produces no artifacts.

`adjudicator_may_vote` defaults to `false`. When false, an adjudicator's vote
file is quarantined with `adjudicator_cannot_vote_by_policy`. When true, the
adjudicator may vote, but an adjudication on a record the same person voted on
is rejected as `adjudicator_conflict_of_interest` unless the policy explicitly
allows player-adjudicators (the current code rejects when the policy is false,
which is the default).

## 3. Loading rules

### Group

- `members` must be a non-empty list, each with a unique `id` and a valid `role`.
- At least one `owner` or `adjudicator` is required.
- `min_votes` defaults to 2 and is clamped to at least 1.
- `consensus_rule` is fixed to `unanimous`; other values are not implemented.
- `private_notes` is fixed to `never_export`; the plugin's privacy floor cannot be
  weakened by group policy.

### Queue

- `records` must be a list; each record needs a unique `id` and a non-empty
  `title`.
- `abstract`, `year`, `doi`, `source` are optional; missing values become empty
  and are listed in `missing`.
- `version` (or `queue_version`) is the stamp votes must match. A list-shaped
  queue is accepted with version `unversioned`; all stamped votes will be stale.
- The queue fingerprint is `SHA-256(canonical_json(records sorted by id))` over
  `id`, `title`, `abstract`, `year`, `doi`.

### Votes

- One JSON file per member under `votes/`; the file name is a fallback member id.
- `member_id` must be a member; observers cannot vote; adjudicators follow the
  policy above.
- `decision` must be `include`, `exclude` or `maybe`.
- `reason_code` is free text up to 40 characters; missing → `UNSPEC` plus a
  warning.
- `rationale` is shared with the group and the adjudicator. It is collapsed,
  truncated to 2,000 characters, credentials are redacted and absolute local
  paths become `[LOCAL_PATH]`.
- `private_note` is parsed only for a count and an end-of-run canary check; the
  text is never serialized.
- `confidence` is kept only when it is a number in `[0, 1]`; otherwise `null`.
- `at` is an optional string; it is not parsed as a datetime.
- Duplicate votes for the same record in one file: the last one wins and a
  `duplicate_vote_last_wins` warning is emitted.
- Unknown record id: the vote is quarantined with `unknown_record`.
- Invalid decision: quarantined with `invalid_decision`.

### Queue version and staleness

A vote is stale when any of these is true:

1. `queue_version` is missing;
2. `queue_version` differs from the queue's `version`;
3. `queue_fingerprint` is present and differs from the computed fingerprint.

Stale votes are excluded from quorum/consensus, named in
`decisions[].stale_votes`, counted in `counts.stale_votes`, and produce a
`stale_vote` issue. A whole file can be stale; each vote is still counted
individually.

### Adjudication

`adjudication.json` is optional. It must contain:

- `adjudicator`: a member with role `adjudicator` or `owner`;
- `queue_version`: must match the current queue;
- `decisions`: a list of `{record_id, decision, rationale, at?}`.

Each decision is rejected when:

- the record id is unknown;
- the decision is not include/exclude/maybe;
- the rationale is missing or shorter than 10 characters;
- the adjudicator voted on that record and `adjudicator_may_vote` is false.

The last valid decision per record wins; duplicates are reported. A stale
adjudication file is ignored as a whole and reported.

## 4. Merge rules

For each queue record, let `current` be the valid, non-stale votes.

| Condition | Status | Final decision |
|---|---|---|
| a valid adjudication exists | `adjudicated` | adjudication decision |
| `len(current) < effective_min_votes` | `needs_votes` | `null` |
| all current decisions equal | `consensus` | that decision |
| otherwise | `conflict` | `null` |

`effective_min_votes = min(policy.min_votes, number of screener/owner members)`,
at least 1. It is reported in `counts.effective_min_votes`.

`maybe` consensus is allowed; `requires_full_text: true` marks it as needing
full-text review, not a final exclusion.

A conflict is never resolved by majority vote. The group's policy is unanimous;
a human adjudicator records the decision, or the record remains in the conflict
list.

## 5. Agreement

For each pair of members who submitted current votes:

```
common = records voted by both
observed = matching decisions / |common|
kappa = (observed - expected) / (1 - expected)
expected = sum over c in {include, exclude, maybe}
           (count_a(c)/n) * (count_b(c)/n)
```

- `kappa` is `null` when `expected >= 0.999999`.
- Pairs with fewer than 10 common records are labelled "descriptive only".
- The report also gives `records_with_two_or_more_votes`, `unanimous_among_those`
  and `percent_unanimous`.

Kappa is not a measure of screening correctness. It measures chance-corrected
agreement on the labels the group chose.

## 6. Privacy rules

| Data | Handling |
|---|---|
| `private_note` | counted, never serialized; `private_note_fields_exported` always 0 |
| credential-like text in `rationale` | `[REDACTED]`, `secret_redacted` critical issue |
| absolute local path in `rationale` | `[LOCAL_PATH]`, `local_path_redacted` medium issue |
| workspace path in an artifact | `${WORKSPACE}` |
| canary in any artifact/result | run becomes `status: error` |
| credential-like file requested | `permission_denied`, content never read |

The plugin does not support an "include private notes" option. If the group wants
the adjudicator to see a reason, it must be written in the shared `rationale`.

## 7. Audit chain

Event fields:

```json
{"seq": 1, "at": "...", "actor": "chen", "role": "adjudicator",
 "action": "merge_started", "target": "queue:v3", "detail": {},
 "prev_hash": "000...", "hash": "..."}
```

```
hash = SHA-256(prev_hash + "\n" + canonical_json(event without "hash"))
```

- Genesis `prev_hash` = 64 zeros.
- `seq` starts at 1 and increases by 1.
- Verification recomputes every hash and checks `prev_hash`.
- The existing log is verified before a write; a broken chain blocks the append.
- Appends use `audit/.audit.lock` (`O_CREAT|O_EXCL`, stale after 60 s) and
  `fsync`.
- The log is single-writer; concurrent writers must serialize through the lock.

Actions recorded: `merge_started`, `votes_loaded` (per member, counts only),
`conflict_detected`, `adjudication_applied`, `privacy_checked`,
`audit_chain_broken`, `artifacts_planned`, `merge_finished` (implicit in the
result), `append_audit` (host action list, not an event).

## 8. Status and counts

| Status | Condition |
|---|---|
| `ok` | all records consensus or adjudicated; no stale/quarantined votes; no privacy redaction; audit chain intact |
| `partial` | any conflict, needs-votes, stale/quarantined vote, privacy redaction, or broken audit chain |
| `empty` | queue has zero records |
| `error` | invalid group/queue/vote input, role denial, permission denial, audit lock failure, or unreadable file |

`counts` includes records, consensus, conflict, adjudicated, needs_votes,
stale_votes, quarantined_votes, private_notes_withheld, secret_redactions, and
effective_min_votes.

## 9. Determinism

- Files are processed in sorted order.
- Events use `run_at` from the case; no wall-clock timestamp is generated.
- Artifact JSON uses insertion order plus stable key order for hashes; CSV uses
  `\n`.
- Identical inputs and `run_at` produce byte-identical `result.json`,
  `final_decisions.json`, `conflict_worksheet.md` and `conflicts.csv`.
- Write mode appends an audit log, so the audit file itself changes by design;
  that is not a determinism failure.

## 10. Boundary cases

| Case | Decision |
|---|---|
| Two screeners, one record, both include | consensus include |
| Two screeners, one include one exclude | conflict, no final decision |
| Two screeners, one maybe one include | conflict |
| Both maybe | consensus maybe, `requires_full_text: true` |
| One vote, min_votes 2 | needs_votes |
| Vote from a removed member | quarantined, member_not_in_group |
| Vote on v2, queue v3 | stale, excluded |
| Queue changed but version not bumped and vote has no fingerprint | cannot detect; the group must bump `version` |
| Adjudicator votes and adjudicates same record | rejected unless policy allows |
| Adjudication before any votes | accepted, marked "without current screener votes" |
| Empty queue | status empty |
| Duplicate record id | error, no merge |
| Duplicate member id | error, no merge |
| Private note only | counted, never visible |
| Secret in a shared rationale | redacted, status partial |
| Audit log missing | treated as an empty chain; verify-audit is `ok` with 0 events |
| Audit log tampered | verify-audit `error`; merge refuses to append and is `partial` |
| Kappa expected agreement 1.0 | kappa `null`, note explains why |
| Fewer than 10 common records | kappa reported but marked descriptive only |
