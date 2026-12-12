# Shared Screening Desk

A self-contained plugin and Skill for reconciling independent literature-screening
votes in a research group. It merges votes by record id, lists only the
disagreements for a meeting, enforces owner/screener/adjudicator roles, withholds
private notes and credentials, and keeps a hash-chained audit log.

Submission for `challenge-8dcf809c` (Research Collaboration Plugins), Bohr
Product 2026-12. The example data is synthetic.

## Quick start

Requirements: Python 3.10+ (tested on 3.11.2), standard library only. No server,
network, account or credential.

```bash
# 1. dry-run merge of the shipped synthetic case
python scripts/run.py \
  --input examples/mini_case.json \
  --task examples/none.md \
  --out /tmp/screening-desk-demo \
  --dry-run --actor chen

# 2. independent validation
python scripts/validate.py \
  --input examples/mini_case.json \
  --result /tmp/screening-desk-demo/result.json

# 3. full synthetic self-test
python scripts/selftest.py
```

Expected last line: `SELF-TEST PASS`.

For a real task, replace the case path with `/input/case.json` and the output
path with `/app/output`.

## What it does

1. **Loads the group contract** — group id, members, roles, policy; duplicate
   member ids and missing owners are rejected.
2. **Loads the queue** — versioned records with title/abstract/year/DOI; duplicate
   ids are rejected; no record is invented.
3. **Loads each screener's vote file** — member must belong to the group, decision
   must be include/exclude/maybe, unknown records are quarantined, last duplicate
   vote wins with a warning.
4. **Detects stale votes** — any vote whose `queue_version` (or optional
   `queue_fingerprint`) does not match the current queue is excluded and named.
5. **Merges by record id** — consensus if all current votes agree; conflict if
   they disagree; needs-votes below quorum; adjudicated if a valid meeting
   decision exists.
6. **Builds a conflict-only worksheet** — title, abstract excerpt, each shared
   rationale, a meeting question and a blank decision line; private notes never
   appear.
7. **Computes descriptive agreement** — pairwise observed agreement and Cohen's
   kappa over include/exclude/maybe, with small-sample warnings.
8. **Appends a hash-chained audit log** — actor, role, action, target, detail,
   `prev_hash`, `hash`; verified before every append and by `verify-audit`.
9. **Enforces privacy and permissions** — role capabilities, read/write scopes,
   dry-run, credential redaction, local-path redaction, private-note canary.
10. **Writes honest output** — `ok/partial/empty/error`, counts, conflicts,
    evidence, uncertainty, missing data, validation checks, artifact hashes.

## Install

The installable plugin is in `plugin/`:

```bash
cd plugin
python entrypoint.py --self-check
```

Copy that directory into the client's local-plugin root under `screening-desk`.
See `plugin/README.md` for the protocol, roles, audit format and the
client-compatibility limitation.

The Skill entry point is `SKILL.md`; the evaluator installs the whole package as
`/skills/shared-screening-desk`.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | agent-facing entry: triggers, workflow, roles, rubric, limits |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果, honest self-test results |
| `plugin/manifest.json` | install contract and role/permission declarations |
| `plugin/entrypoint.py` | stdio JSON protocol and `--self-check` |
| `plugin/screening_desk.py` | merge engine, role checks, privacy, audit, reports |
| `plugin/README.md` | plugin install and protocol |
| `scripts/run.py` | host adapter: case.json -> plugin -> `/app/output` |
| `scripts/validate.py` | independent validator |
| `scripts/selftest.py` | synthetic end-to-end test |
| `references/method.md` | consensus, conflict, stale, kappa, audit rules |
| `references/output-contract.md` | field-by-field output contract |
| `references/failure-modes.md` | role/conflict/stale/privacy handling |
| `examples/mini_case.json` | synthetic group case |
| `examples/workspace/` | synthetic group, queue and two vote files |
| `examples/expected.md` | synthetic expected output |

## Roles at a glance

| Role | Can vote | Can merge | Can adjudicate | Can append audit |
|---|---|---|---|---|
| owner | yes | yes | yes | yes |
| adjudicator | only if policy allows | yes | yes | yes |
| screener | own file | no | no | no |
| observer | no | no | no | no |

## Scope and limits

- One queue and one votes directory; no server, cross-device sync or database.
- JSON vote files only; no Excel/CSV/Zotero import.
- Unanimous consensus only; no majority/weighted voting.
- Kappa is descriptive, not a correctness measure; undefined in degenerate cases.
- Private notes are never exported, by design; move content into `rationale` if
  the group needs it.
- The audit chain detects accidental edits and simple tampering, not a malicious
  writer who recomputes the whole chain.
- Member identity comes from the vote file/host; the plugin does not
  cryptographically authenticate it.
- No official score, benchmark or real collaborator study is claimed.

## Tested environment

- Python 3.11.2, Windows 11, PowerShell.
- The synthetic self-test passes 58 checks.
- The Science Space desktop client (target 2026.12) was **not available** in this
  environment. Client installation is unverified; the plugin was tested through
  its stdio protocol and host adapter. See `SUBMISSION.md`.

## Maintenance

- Version: 1.0.0.
- To add a role, edit `ROLE_CAPS` in `plugin/screening_desk.py` and the manifest;
  update `references/method.md`; rerun `scripts/selftest.py`.
- To change the consensus rule, edit `merge_records` and the policy schema; the
  current implementation is unanimous only.
- To change the audit schema, update `make_event`, `audit_hash`,
  `verify_audit_text`, the manifest note, and the validator; old logs will fail
  verification, which is intentional.
- Keep the package under 50 UTF-8 text files, 500 KB per file and 2 MB total; no
  binaries, no symlinks, no credentials.

## License

Text and code are provided for the challenge submission. Add a project-level
license before public redistribution if required by the host repository.
