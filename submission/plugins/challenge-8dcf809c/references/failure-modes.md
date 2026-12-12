# Shared Screening Desk — failure modes

The rule is: never invent a vote or decision, never expose a private note or
credential, never append to a broken audit chain, and always leave a structured
result.

## Group and queue

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| `group.json` missing | stop before merge | `status: error`, `file_missing` | restore the group file |
| group JSON invalid | stop | `status: error`, `invalid_json` with line | fix JSON |
| duplicate member id | stop | `status: error`, `invalid_group` | make member ids unique |
| no owner/adjudicator | stop | `status: error`, `invalid_group` | add an owner or adjudicator |
| unknown role | stop | `status: error`, `invalid_group` | use owner/adjudicator/screener/observer |
| queue missing | stop | `status: error`, `file_missing` | restore `queue/records.json` |
| queue JSON invalid | stop | `status: error`, `invalid_json` | fix JSON |
| duplicate record id | stop | `status: error`, `invalid_queue` | make record ids unique |
| record without id/title | stop | `status: error`, `invalid_queue` | add the missing field |
| empty queue | no merge | `status: empty`, no decisions/artifacts | confirm the queue is intentional |
| more than 5,000 records | stop | `status: error`, `record_limit` | split the queue |
| votes directory missing | stop | `status: error`, `file_missing` | create `votes/` |
| too many votes | stop | `status: error`, `vote_limit` | split the queue |

## Votes and adjudication

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| vote file for non-member | whole file quarantined | `member_not_in_group` | add the member or remove the file |
| observer vote file | quarantined | `observer_cannot_vote` | let a screener vote |
| adjudicator vote without policy | quarantined | `adjudicator_cannot_vote_by_policy` | set `adjudicator_may_vote: true` or use a screener |
| invalid decision | vote quarantined | `invalid_decision` | use include/exclude/maybe |
| unknown record id | vote quarantined | `unknown_record` | fix the id or the queue |
| duplicate vote in one file | last wins | `duplicate_vote_last_wins` warning | keep one vote per record |
| missing `reason_code` | vote counts, `UNSPEC` | `missing_reason_code` warning | add a reason code |
| missing rationale | vote counts | `missing.rationale` | add a shared rationale |
| vote missing `queue_version` | stale, excluded | `stale_vote`, `missing_queue_version` | re-export with the current version |
| vote on old version | stale, excluded | `stale_vote`, `queue_version_mismatch` | re-vote or confirm the queue |
| vote fingerprint mismatch | stale, excluded | `stale_vote`, `queue_fingerprint_mismatch` | re-export |
| queue changed without version bump | cannot detect | no issue | always bump `version` when records change |
| adjudicator not owner/adjudicator | adjudication rejected | `invalid_adjudicator` | use a valid adjudicator |
| stale adjudication file | ignored | `stale_adjudication_file` | re-stamp `queue_version` |
| adjudication missing rationale | rejected | `adjudication_missing_rationale` | write at least 10 characters |
| adjudicator voted on record | rejected | `adjudicator_conflict_of_interest` | use a different adjudicator |
| duplicate adjudication | last wins | `duplicate_adjudication_last_wins` | keep one |
| adjudication before votes | accepted, noted | "without current screener votes" | confirm the meeting decision |

## Quorum and consensus

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| fewer than `min_votes` current votes | `needs_votes`, no final | `quorum_not_reached` | collect another vote |
| all current votes agree | `consensus` | final decision | none |
| all current votes `maybe` | `consensus: maybe` | `requires_full_text: true` | do full-text review |
| current votes disagree | `conflict`, no final | conflict worksheet entry | meet and adjudicate |
| one vote and `min_votes` 1 | consensus with that vote | final decision | confirm the policy is intentional |
| `effective_min_votes` clamped down | counts show the clamp | policy warning | add voters or lower policy |

## Privacy and credentials

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| `private_note` present | counted, discarded | `private_notes_withheld`, `private_note_withheld: true` | none; content is intentionally invisible |
| private note contains a canary | never serialized; post-check passes | `privacy.checks` ok | none |
| credential in shared rationale | redacted | `secret_redacted` critical, status partial | rotate the credential |
| absolute local path in rationale | `[LOCAL_PATH]` | `local_path_redacted` | remove the path |
| workspace path in artifact | `${WORKSPACE}` | `absolute_paths_in_output` | none |
| `.env`/`id_rsa` requested as an input | refused | `permission_denied` | keep credentials out of the workspace |
| private note leaks (defect) | run becomes error | `private_note_not_exported: false`, validation error | stop and fix the plugin before sharing |

## Roles and permissions

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| missing `actor_id` | stop before votes | `status: error`, `actor_required` | pass the acting member |
| actor not in group | stop | `unknown_actor` | add the member or use a valid actor |
| screener runs merge | stop | `permission_denied`, no artifacts | ask owner/adjudicator |
| observer runs merge | stop | `permission_denied` | read-only role |
| path `../outside` | refuse before opening | `permission_denied` | keep inputs in the workspace |
| absolute path | refuse | `permission_denied` | use a relative path |
| symlink | refuse | `permission_denied` | copy the real file |
| write outside `output/` | refuse | `permission_denied` | use the declared output |
| audit append in dry-run | refuse | `permission_denied` | use `--no-dry-run` |
| `audit/audit-log.jsonl` not writable | error/partial | `audit_locked` or `permission_denied` | fix permissions or release the lock |

## Audit

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| no audit log | treated as empty chain | `integrity.ok: true`, 0 events | none |
| broken chain | no append | `audit_chain_broken` critical, partial | restore the log from a known-good copy |
| tampered line | verify fails | `verify-audit` status error, `integrity.error` | investigate; do not silently truncate |
| two writers | second waits, then `audit_locked` | error | serialize writers |
| stale lock >60 s | removed and retried | none or `audit_locked` | confirm no writer is active |
| crash during append | partial line possible | verify fails on next run | restore from backup |

## Output and contract

| Situation | Plugin behaviour | Caller sees | Human action |
|---|---|---|---|
| output contract unknown key | echo, null value | `unmapped` list | map it in the host if needed |
| contract not an object | echo verbatim | `contract_compliance.note` | inspect manually |
| artifact hash mismatch | host validation fails | `validation.errors` | rerun; do not ship |
| status partial | artifacts still produced | review conflicts/needs-votes | hold the meeting |
| status error | no fabricated decisions | error code/message | fix input/permission |
| timeout | host records `plugin_failed` | error with stdout/stderr tail | raise timeout or split queue |

## Recovery rules

1. Never edit `result.json` to make validation pass; fix the input or plugin.
2. Never delete a vote to silence a conflict; adjudicate or collect the missing
   vote.
3. Keep the original group/queue/votes; the plugin writes only `output/` and
   `audit/`.
4. If a vote was cast on an old queue, re-vote; do not edit the queue version to
   make it current.
5. If the audit chain is broken, restore a known-good log and record the incident
   outside the log; do not recompute hashes by hand.
