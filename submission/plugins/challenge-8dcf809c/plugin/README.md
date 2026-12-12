# Shared Screening Desk plugin package

`screening-desk` is a local-task plugin for group literature screening. It merges
independent `include`/`exclude`/`maybe` votes by record id, surfaces disagreements,
enforces roles, withholds private notes and credentials, and appends a
hash-chained audit log. Python 3.10+ standard library only; no server, network or
credential.

## Files

| File | Role |
|---|---|
| `manifest.json` | id, version, roles, permissions, scopes, dry-run contract |
| `entrypoint.py` | request/response adapter, `--self-check` |
| `screening_desk.py` | core implementation |
| `README.md` | this file |

## Install

1. Create `<local-plugin-root>/screening-desk/`.
2. Copy `manifest.json`, `entrypoint.py`, `screening_desk.py` and `README.md`.
3. Verify:

   ```bash
   cd <local-plugin-root>/screening-desk
   python entrypoint.py --self-check
   ```

   Expected JSON contains `"ok": true`, 2 records and 1 conflict.

4. Register the directory with the host's local-plugin loader, or invoke the
   entry point with a request file. The host must pass an absolute
   `workspace.root`; every other path is relative to it.

No package manager, compiled extension or post-install script. Uninstall by
deleting the directory.

## Protocol

`stdio-json-v1`: one JSON request in, one JSON response out; diagnostics on
stderr.

```bash
python entrypoint.py --request request.json
python entrypoint.py --stdin < request.json
python entrypoint.py --request request.json --response response.json
```

Request:

```json
{
  "protocol": "bohrium.plugin.request/v1",
  "case_id": "case-001",
  "command": "merge",
  "dry_run": true,
  "actor_id": "chen",
  "workspace": {
    "root": "C:\\research\\review",
    "group_file": "group.json",
    "queue_file": "queue/records.json",
    "votes_dir": "votes",
    "adjudication_file": "adjudication.json",
    "audit_log": "audit/audit-log.jsonl",
    "output_dir": "output"
  },
  "options": {"min_votes": 2},
  "run_at": "2026-12-05T10:00:00Z"
}
```

`command` is `merge` (default) or `verify-audit`. `verify-audit` reads only the
audit log and returns its chain status; it does not require an actor or produce
artifacts.

Response fields:

| Field | Meaning |
|---|---|
| `status` | `ok`, `partial`, `empty` or `error` |
| `actor` | id, role, capabilities, allowed actions |
| `group` | group id/title, members, queue version/fingerprint, policy |
| `counts` | records, consensus, conflict, adjudicated, needs votes, stale, quarantined, private notes, redactions |
| `decisions` | one entry per record with status, final decision, votes, adjudication |
| `conflicts` | subset needing discussion |
| `needs_votes` | subset below quorum |
| `agreement` | pairwise observed agreement and Cohen's kappa |
| `audit` | log path, appended flag, events, chain head, integrity, preview |
| `privacy` | withheld private notes, secret redactions, path redactions, checks |
| `permissions` | declared, used, denied, network flag, scope |
| `issues` | conflict/quorum/stale/privacy/audit findings |
| `artifacts` | path, kind, SHA-256, bytes, content, workspace-write flag |

Exit code 0 whenever a structured response was produced, including
`status: error`; 2 for a malformed invocation/request.

## Roles

The manifest declares capabilities; `screening_desk.execute` enforces them:

| Role | Capabilities |
|---|---|
| `owner` | read, merge, adjudicate, write_audit, manage |
| `adjudicator` | read, merge, adjudicate, write_audit |
| `screener` | read, vote |
| `observer` | read |

A screener running `merge` gets `permission_denied` before votes are loaded. An
adjudicator cannot vote unless the group policy sets
`adjudicator_may_vote: true`; even then, an adjudication on a record the same
person voted on is flagged as a conflict of interest unless the policy allows it.

## Permissions

```json
[
  {"name": "files.read", "scope": ["${workspace}/group.json", "${workspace}/queue/**", "${workspace}/votes/**", "${workspace}/adjudication.json", "${workspace}/audit/audit-log.jsonl"]},
  {"name": "files.write", "scope": ["${workspace}/output/**"]},
  {"name": "audit.append", "scope": ["${workspace}/audit/audit-log.jsonl"]}
]
```

Enforcement is in `Sandbox`:

- reads require a relative path under `workspace.root`;
- absolute paths, `..`, symlinks, non-allowed suffixes and credential-like names
  (`.env`, `id_rsa`, `credentials.json`, `secrets.json`, `*.pem`, `*.key`) are
  refused;
- writes are confined to `output/`; audit append is confined to
  `audit/audit-log.jsonl`;
- dry-run refuses all workspace writes;
- group/queue/vote/adjudication files are hashed before and after; a change is a
  validation error.

No network permission; no network module imported.

## Privacy

- `private_note` is parsed only for a count and an end-of-run canary check, then
  discarded in memory. It is never written to `result.json`, artifacts, reports
  or the audit log. `private_note_fields_exported` is always 0.
- Credential patterns in a shared `rationale` are replaced with `[REDACTED]`; an
  `secret_redacted` issue is emitted.
- Absolute local paths in rationales become `[LOCAL_PATH]`; workspace paths in
  artifacts become `${WORKSPACE}`.
- A canary post-check scans every artifact and the result skeleton for any
  private-note text; a hit makes the run `status: error`.

## Audit log

Each event is one JSON line:

```json
{"seq": 1, "at": "2026-12-05T10:00:00Z", "actor": "chen", "role": "adjudicator",
 "action": "merge_started", "target": "queue:v3",
 "detail": {"dry_run": true, "records": 7, "votes": 13},
 "prev_hash": "000...", "hash": "..."}
```

`hash = SHA-256(prev_hash + "\n" + canonical_json(event without hash))`; the
genesis `prev_hash` is 64 zeros. `verify_audit_text` recomputes every hash and
checks `seq`/`prev_hash`. Write mode appends under a lock file with `fsync`;
if the existing chain is broken, nothing is appended and the run is `partial`.

Limitation: the chain detects accidental edits and simple tampering, not a
malicious writer who recomputes the entire chain from genesis.

## Dry-run

Dry-run is the default. It reads the workspace, returns artifact content and an
`audit.preview.jsonl` chain, and writes nothing. `--no-dry-run` on
`scripts/run.py` writes `output/` and appends the audit log.

## Tests

```bash
python ../scripts/selftest.py     # 58 synthetic checks
python entrypoint.py --self-check
```

## Compatibility and known limitation

Target surface: Bohr Science Space 2026.12 desktop, local task. Developed and
tested on Python 3.11.2 / Windows 11. It has **not** been installed inside a
Science Space desktop client build in this environment, and the client's internal
DSH bundle format (`package.json` + `cordis.patch.yml`) is not reproduced here.
The manifest is the portable install contract used by `scripts/run.py`; a
client-side DSH wrapper would need to be generated against the published
compatibility list and re-tested on a second machine. This limitation is stated
in `SUBMISSION.md`.

## Version

1.0.0. MIT license for the submission; add a project-level license before public
redistribution if required by the host repository.
