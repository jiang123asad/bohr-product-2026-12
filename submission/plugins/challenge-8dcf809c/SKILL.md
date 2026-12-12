---
name: shared-screening-desk
description: Merge independent literature-screening votes from two or more collaborators by record id, surface only the disagreements for a meeting, enforce owner/screener/adjudicator roles, withhold private notes and credentials, and append a hash-chained audit log; use when a group shares a reading queue and needs a conflict worksheet, final decisions, agreement statistics or a reviewable screening handoff. Triggers include 双人筛选, 文献筛选分歧, 共享阅读队列, 课题组筛文献, 仲裁, conflict worksheet, screening reconciliation, reviewer disagreement.
---

# Shared Screening Desk — group reading-queue reconciliation

A local, server-free plugin for the step after two collaborators have screened the
same records: merge their votes, show only what needs discussion, record the
adjudicated decision, and leave an audit trail that a third person can verify.
It does not search databases, read full texts, or decide eligibility for the
group. It reconciles the judgments the group already recorded.

## When to use

Use when:

- two or more screeners independently labeled the same queue
  (`include` / `exclude` / `maybe`), and
- the group wants a conflict-only meeting list, a final decisions file, and/or a
  record of who decided what and when.

Typical requests: "which records do Alice and Bob disagree on", "merge these two
screening sheets", "make a conflict worksheet for Thursday", "who changed the
queue after I voted", "we need an audit trail for the screening", "what is our
agreement".

Do not use for:

- live database search, deduplication of bibliographic records, or full-text
  eligibility;
- assigning reviewers to manuscripts (different workflow);
- replacing a systematic-review protocol, PRISMA counting or a statistical
  measure of reliability;
- storing private reasoning that must never leave one person's machine — the
  plugin deliberately never exports `private_note`.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | case id, workspace block, `actor_id`, optional `options`, `output_contract` |
| `<workspace>/group.json` | yes | group id/title, members with roles, policy |
| `<workspace>/queue/records.json` | yes | queue `version`, records with id/title/abstract/year/doi/source |
| `<workspace>/votes/<member>.json` | yes | one vote file per screener, stamped with `queue_version` |
| `<workspace>/adjudication.json` | no | decisions already made in a meeting, stamped with `queue_version` |
| `<workspace>/audit/audit-log.jsonl` | no | existing hash-chained audit log |

`group.json`:

```json
{
  "group_id": "green-space-review",
  "title": "Urban green space and health",
  "members": [
    {"id": "alice", "name": "Alice", "role": "screener"},
    {"id": "bob", "name": "Bob", "role": "screener"},
    {"id": "chen", "name": "Chen", "role": "adjudicator"},
    {"id": "dana", "name": "Dana", "role": "observer"}
  ],
  "policy": {
    "min_votes": 2,
    "consensus_rule": "unanimous",
    "adjudicator_may_vote": false,
    "private_notes": "never_export"
  }
}
```

`votes/<member>.json`:

```json
{
  "member_id": "alice",
  "queue_version": "v3",
  "votes": [
    {"record_id": "R001", "decision": "include", "reason_code": "POP",
     "rationale": "Adult cohort in the target city.",
     "private_note": "never exported", "confidence": 0.86,
     "at": "2026-12-05T08:10:00Z"}
  ]
}
```

`adjudication.json`:

```json
{
  "adjudicator": "chen",
  "queue_version": "v3",
  "decisions": [
    {"record_id": "R003", "decision": "include",
     "rationale": "Birth outcomes are a secondary endpoint; include for full text.",
     "at": "2026-12-05T09:30:00Z"}
  ]
}
```

The adapter accepts `workspace` as a string, `workspace_root`, `input_dir`, and
top-level aliases `group_file`, `queue_file`, `votes_dir`, `adjudication_file`,
`audit_log`, `output_dir`. Missing optional adjudication is normal; missing
required group/queue/votes directory is a structured error.

## Outputs

| File | Purpose |
|---|---|
| `/app/output/result.json` | contract result: case id, status, actor/role, group, counts, decisions, conflicts, needs-votes, agreement, audit, privacy, permissions, evidence, uncertainty, validation |
| `/app/output/plugin_report.json` | full request/response of the installed plugin |
| `artifacts/final_decisions.json` | one decision per queue record, with votes and adjudication |
| `artifacts/conflict_worksheet.md` | meeting-ready worksheet: title, abstract excerpt, each shared rationale, a blank decision line |
| `artifacts/conflicts.csv` | index of conflicts for sorting/tracking |
| `artifacts/screening_report.md` | progress, agreement, privacy, audit chain, limits |
| `artifacts/screening_report.json` | machine-readable report |
| `artifacts/audit.preview.jsonl` | this run's hash-chained audit events (dry-run preview) |
| `workspace/audit/audit-log.jsonl` | appended log in `--no-dry-run` mode only |

Private notes never appear in any output. If `adjudication.json` supplied
decisions, `adjudication.applied.json` is also written.

## Workflow

Installed path: `/skills/shared-screening-desk`.

```bash
SKILL_DIR=/skills/shared-screening-desk
```

### 1. Merge votes in dry-run

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --dry-run
```

The actor must be the owner or adjudicator (role capability `merge`). The plugin
reads the queue, each vote file and the optional adjudication file; it creates
nothing in the workspace.

### 2. Read the conflict worksheet

Open `/app/output/artifacts/conflict_worksheet.md`. Each conflict shows:

- record id, title, year, DOI, abstract excerpt;
- each current screener's decision, reason code and **shared** rationale;
- a meeting question and a blank decision/rationale/adjudicator line.

Private notes are replaced by a count only. The report also lists records that
still need votes and any stale votes excluded because the queue version changed.

### 3. Record the meeting decision and rerun

Write `adjudication.json` in the workspace (or edit the existing one), stamped
with the current `queue_version`. Rerun the merge:

```bash
python "$SKILL_DIR/scripts/run.py" --input /input/case.json --out /app/output --dry-run
```

An adjudication is valid only when:

- the adjudicator is an `adjudicator` or `owner`;
- `queue_version` matches the current queue;
- the record exists;
- `rationale` has at least 10 characters;
- the adjudicator did not vote on that record, unless the group sets
  `adjudicator_may_vote: true`.

Invalid or stale adjudications are reported, not applied.

### 4. Write workspace artifacts and append the audit log

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --out /app/output \
  --no-dry-run
```

This writes `<workspace>/output/` and appends
`<workspace>/audit/audit-log.jsonl` under a single-writer lock. The audit chain
is verified before appending; if it is broken, nothing is appended and the
result is `partial`.

### 5. Verify the audit chain

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --out /app/output \
  --dry-run --command verify-audit --actor chen
```

Expected: `status: ok` and `audit.integrity.ok: true` when every event's
`prev_hash` and `hash` match. Tampering with any line makes it `error`.

### 6. Validate independently

```bash
python "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit 0 means no structural errors. The validator re-reads the group, queue and
vote files, checks decision coverage, vote accounting, conflict/needs-vote
consistency, private-note non-disclosure, audit chain, artifact hashes and
contract preservation.

### 7. Self-test

```bash
python "$SKILL_DIR/scripts/selftest.py"
```

Expected last line: `SELF-TEST PASS`. The test uses synthetic fixtures only.

## Plugin architecture

```
plugin/
  manifest.json        install contract: id, version, roles, permissions, scopes
  entrypoint.py        stdio JSON protocol; --self-check
  screening_desk.py    sandbox, loaders, role checks, merge, agreement, audit, reports
scripts/
  run.py               host adapter: case.json -> plugin -> /app/output
  validate.py          independent validator
  selftest.py          synthetic end-to-end test
```

`run.py` is the only component that knows `/input` and `/app/output`. The plugin
receives an absolute `workspace.root` and relative paths, and returns artifact
content plus metadata. That keeps the plugin portable across the Science Space
local task, a terminal and CI.

## Roles and permissions

| Role | Read group/queue | Vote | Merge | Adjudicate | Append audit |
|---|---|---|---|---|---|
| `owner` | yes | yes | yes | yes | yes |
| `adjudicator` | yes | only if `adjudicator_may_vote` | yes | yes | yes |
| `screener` | yes | yes, own file | no | no | no |
| `observer` | yes | no | no | no | no |

The plugin enforces capabilities at run time, not only in the manifest. A
screener who runs `merge` gets `status: error`, `permission_denied`, no votes
loaded and no artifacts produced.

| Permission | Scope | Enforcement |
|---|---|---|
| `files.read` | `group.json`, `queue/**`, `votes/**`, `adjudication.json`, `audit/audit-log.jsonl` | absolute paths, `..`, symlinks, non-allowed suffixes and credential-like names refused |
| `files.write` | `${workspace}/output/**` | dry-run refused; never writes an input path |
| `audit.append` | `${workspace}/audit/audit-log.jsonl` only | dry-run refused; single-writer lock; chain verified before append |
| `network` | none | no network module imported or called |

## Method and decision rules

### Quorum

`min_votes` is a policy target, clamped to the number of `screener`/`owner`
members. A record needs at least that many **current** (non-stale) valid votes to
receive a decision. Below quorum: `status: needs_votes`.

### Consensus

If all current votes have the same decision, the record is `consensus` with that
decision. `maybe` consensus is allowed but sets `requires_full_text: true`; it is
not a final exclusion.

### Conflict

If current votes disagree, the record is `conflict`, `final_decision: null`, and
`needs_discussion: true`. Only these records appear in the conflict worksheet.
A conflict is never resolved by majority voting: the group's policy is
unanimous, and a human adjudicator records the decision.

### Adjudication

A valid adjudication replaces the conflict with `status: adjudicated` and records
`decided_by`, `decided_at`, and the rationale. It is accepted even if it differs
from a screener's vote, but the difference is noted. A stale adjudication
(`queue_version` mismatch) is ignored and reported.

### Queue versions and stale votes

Every vote carries `queue_version`; an optional `queue_fingerprint` is compared
to the SHA-256 of the canonical records. A vote is stale when:

- `queue_version` is missing;
- `queue_version` differs from the queue;
- `queue_fingerprint` is present and differs.

Stale votes are excluded from consensus, named in
`decisions[].stale_votes`, and counted in `counts.stale_votes`. This is the
answer to "one member changed the data; how does the other know?" — the other
member's vote no longer silently counts.

### Agreement

For each pair of voters with common current records:

- observed agreement = matching decisions / common records;
- Cohen's kappa over `include`/`exclude`/`maybe`.

Kappa is `null` when expected agreement is 1.0, and the pair is marked
"descriptive only" when there are fewer than 10 common records. The plugin never
claims kappa measures screening correctness.

### Audit chain

Each event:

```json
{"seq": 1, "at": "...", "actor": "chen", "role": "adjudicator",
 "action": "merge_started", "target": "queue:v3", "detail": {...},
 "prev_hash": "000...", "hash": "..."}
```

`hash = SHA-256(prev_hash + "\n" + canonical_json(event without hash))`.
The first `prev_hash` is 64 zeros. Verification recomputes every hash and checks
`seq` and `prev_hash`. Appends use a lock file and `fsync`; the log is
append-only.

### Decision status values

| Status | Meaning |
|---|---|
| `consensus` | all current votes agree |
| `conflict` | current votes disagree; needs adjudication |
| `adjudicated` | a valid adjudication exists |
| `needs_votes` | fewer than `min_votes` current votes |
| `empty` | queue has zero records (run-level status) |

Run-level status:

- `ok`: no conflicts, no needs-votes, no stale/quarantined votes, no privacy
  redaction;
- `partial`: any of the above remains, or the audit chain is broken;
- `empty`: no records;
- `error`: invalid input, role denial, permission denial or unreadable file.

## Failure handling

| Situation | Action |
|---|---|
| `group.json` missing/invalid | `status: error`, `invalid_group`/`file_missing`; no merge |
| duplicate member ids | `status: error`, `invalid_group` |
| no owner/adjudicator | `status: error`, `invalid_group` |
| queue missing/not JSON | `status: error`, `invalid_queue`/`invalid_json`; no invented records |
| duplicate record ids | `status: error`, `invalid_queue` |
| empty queue | `status: empty`; no decisions |
| votes directory missing | `status: error`, `file_missing`; no quorum |
| vote file for non-member | vote file quarantined, `member_not_in_group` |
| observer vote | quarantined, `observer_cannot_vote` |
| adjudicator votes without policy | quarantined, `adjudicator_cannot_vote_by_policy` |
| missing/invalid decision | vote quarantined, `invalid_decision` |
| unknown record in vote | vote quarantined, `unknown_record` |
| duplicate vote in one file | last vote wins, warning |
| vote on old queue version | vote stale, excluded, named |
| vote missing `queue_version` | stale, `missing_queue_version` |
| adjudicator not owner/adjudicator | adjudication rejected |
| adjudication on old queue | rejected, `stale_adjudication_file` |
| adjudicator voted on the record | rejected as conflict of interest unless policy allows |
| private note present | counted, never serialized |
| credential in rationale | redacted, `secret_redacted` critical, status partial |
| local path in rationale | replaced with `[LOCAL_PATH]`, status partial |
| audit chain broken | no append, `audit_chain_broken` critical, status partial |
| audit lock held | `audit_locked`, no append, status error |
| dry-run write attempt | `PermissionDenied`, no write |
| path outside workspace | `permission_denied`, path not opened |
| credential-like file requested | `permission_denied`, content never read |
| output contract unknown key | echoed; null in `values`; listed in `unmapped` |

## Limits

- One queue and one votes directory per run; no cross-device sync, server or
  database. Members hand off files or a shared folder.
- Votes are JSON; the plugin does not parse Excel, CSV or Zotero exports.
- Consensus is unanimous only. Majority/weighted voting is not implemented; use
  an adjudicator.
- Kappa is descriptive, not a measure of correctness; it is undefined for some
  small or degenerate samples.
- `private_note` is never exported, so the adjudicator cannot see it by design.
  If the group needs that content, it must be moved into the shared `rationale`
  before the run.
- The audit log detects accidental edits and simple tampering, not a malicious
  writer who recomputes the whole chain from genesis.
- The plugin does not verify that a vote was actually cast by the named member;
  the host/account layer must establish identity.
- No official score, benchmark or real collaborator study is claimed.

## Minimal example (synthetic, not a formal case answer)

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input "$SKILL_DIR/examples/mini_case.json" \
  --task "$SKILL_DIR/examples/none.md" \
  --out /tmp/screening-desk-mini \
  --dry-run --actor chen
```

Expected: 7 records, 13 votes, 3 consensus, 3 conflicts (R002, R003, R006), 1
needs-votes (R007), 1 private note withheld, 1 credential redacted, status
`partial`; validator `ok: true`. See `examples/expected.md`. All names, records,
DOIs and notes are synthetic.

## Files

```
SKILL.md
SUBMISSION.md
README.md
GITHUB_URL.txt
plugin/manifest.json
plugin/entrypoint.py
plugin/screening_desk.py
plugin/README.md
scripts/run.py
scripts/validate.py
scripts/selftest.py
references/method.md
references/output-contract.md
references/failure-modes.md
examples/mini_case.json
examples/expected.md
examples/none.md
examples/workspace/group.json
examples/workspace/queue/records.json
examples/workspace/votes/alice.json
examples/workspace/votes/bob.json
```

Version 1.0.0. Python 3.10+ standard library only. No network, no credentials.
