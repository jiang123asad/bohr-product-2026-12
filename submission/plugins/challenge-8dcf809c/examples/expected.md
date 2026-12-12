# Expected output for the synthetic screening-desk fixture

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

Input: `examples/mini_case.json` + `examples/workspace/` (group, 7 records,
Alice/Bob votes). All records, names, DOI-like strings, private notes and the
credential string are invented for testing.

## Expected status and counts

| Field | Expected |
|---|---|
| `status` | `partial` (3 conflicts, 1 quorum gap, 1 redaction) |
| `counts.records` | 7 |
| `counts.consensus` | 3 (R001, R004, R005) |
| `counts.conflict` | 3 (R002, R003, R006) |
| `counts.needs_votes` | 1 (R007: only Bob voted) |
| `counts.stale_votes` | 0 |
| `counts.private_notes_withheld` | 1 (Alice's R003 private note) |
| `counts.secret_redactions` | 1 (Bob's R002 rationale contains a password) |

## Expected decisions

| Record | Status | Final | Why |
|---|---|---|---|
| R001 | consensus | include | Alice and Bob include |
| R002 | conflict | null | Alice includes; Bob excludes |
| R003 | conflict | null | Alice includes; Bob excludes |
| R004 | consensus | exclude | both exclude |
| R005 | consensus | include | both include |
| R006 | conflict | null | Alice `maybe`; Bob `include` |
| R007 | needs_votes | null | only Bob voted |

## Expected agreement

Alice vs Bob: 6 common current records, observed agreement 0.5, Cohen's kappa
0.143. The pair is marked "descriptive only, fewer than 10 common records".
Kappa must not be presented as a measure of screening correctness.

## Expected privacy

- The string `PRIVATE_NOTE_CANARY_ALICE_9f2c` must not appear in any artifact or
  in `result.json`.
- The string `SYNTHETIC_PLACEHOLDER_9f2c` must not appear anywhere; Bob's rationale
  shows `[REDACTED]`.
- A local absolute path must not appear; it becomes `[LOCAL_PATH]`.
- `privacy.private_note_fields_exported` is `0`.
- `privacy.secrets_redacted` is `1`.
- `permissions.used` in dry-run is `["files.read"]`.

## Expected artifacts

```
artifacts/final_decisions.json
artifacts/conflict_worksheet.md
artifacts/conflicts.csv
artifacts/screening_report.md
artifacts/screening_report.json
artifacts/audit.preview.jsonl
```

The worksheet mentions R002, R003 and R006 with both shared rationales and a
blank decision line. `final_decisions.json` has seven entries, no
`private_note` key, and `private_note_withheld` flags where applicable.

## Expected audit

Dry-run: `audit.appended: false`, 8 preview events, chain starts at 64 zeros and
every `hash` verifies. Write mode: `audit/audit-log.jsonl` is appended under a
lock; `--command verify-audit` returns `status: ok`. Tampering with any event
changes its hash and makes verification fail.

## Commands

```bash
python scripts/run.py \
  --input examples/mini_case.json \
  --task examples/none.md \
  --out /tmp/screening-desk-mini \
  --dry-run --actor chen
python scripts/validate.py \
  --input examples/mini_case.json \
  --result /tmp/screening-desk-mini/result.json
```

`validate.py` should exit 0 with `ok: true` and no errors/warnings. The status is
still `partial` because the workflow legitimately has conflicts and a quorum gap;
that is not a structural failure.
