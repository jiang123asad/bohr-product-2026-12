# Failure modes and recovery

The Skill is judged by what it refuses to claim as much as by what it writes.
Every row below is implemented in `scripts/run.py` and, where structural, checked
again by `scripts/validate.py`.

## Empty and missing input

| Situation | `status` | Behaviour |
|---|---|---|
| `/input` has no files | `empty` | `counts.files = 0`, empty lists, an explicit summary; `run.py` exits 0 |
| `case.json` absent | `error` | `summary` names the missing path; no files or archive invented; `run.py` exits 2 |
| `case.json` invalid JSON | `error` | parser message recorded; no partial library |
| `case.json` has no `output_contract` | `ok` | `output_contract: null`, `contract_compliance.preserved: false` |

An `empty` result is not a failure of the tool; it is an honest statement about
the snapshot. It is never upgraded to `ok` by adding examples.

## Unreadable, binary and oversized files

- Raw bytes are always hashed if the file can be opened. The file is archived
  byte-for-byte.
- Text extraction failure sets `files[].status = "unreadable"`, records
  `text_error`, and adds an `unreadable_file` conflict.
- A PDF needs the optional `pypdf` package. Without it, the error says
  `PDF text extraction requires optional pypdf; not installed`. The file is not
  dropped from the manifest.
- Files larger than 4 MiB are hashed in full but only the first 4 MiB is
  decoded for metadata/text comparison. This is recorded in `text_error` when it
  affects extraction. (The archive copy remains complete.)
- A permission error on read becomes `cannot read: ...`, a `partial` status, and
  a conflict; it is never reported as "all files processed".

## Conflicting metadata

| Conflict | Default | After a decision |
|---|---|---|
| Declared checksum differs from content | `hash_mismatch` / critical / open | Resolution records which value is authoritative; both values remain in `values` |
| Declared year differs from filename year | `metadata_mismatch` / major / open | `keep_declared_metadata` or `accept_extracted_metadata` |
| Declared title differs from H1 | `metadata_mismatch` / minor / open | Same decision vocabulary |
| Duplicate content with different DOI/year | `duplicate_metadata_divergence` / major / open | `keep_both_versions` keeps both records and notes the divergence |
| Same version label twice | `version_branch` / major | `needs_review` unless a human states the order |
| Same timestamp twice | `version_timestamp_collision` / minor | Label/path tie-break is disclosed |

A decision without a matching `conflict_id` is recorded in `uncertainty`; it does
not silently create a conflict.

## Version ambiguity

- If a group has no timestamp and no numeric label, `ordering_basis` says
  `path`, and the chain is marked with `uncertainty`.
- If a file's name says `final` but its timestamp is older than a `draft`, the
  timestamp wins and the label conflict is reported.
- No file is ever removed from a chain to make the chain look clean.

## Archive failures

| Situation | Behaviour |
|---|---|
| Copy hash differs from source | `RuntimeError`; no success result; partial archive may remain for inspection |
| Disk full / permission denied | Error propagates with the path; `result.json` from a previous stage remains |
| Re-run with same snapshot | Archive is rebuilt deterministically; objects are byte-identical |
| Restore requested | Copy from `archive_path` to `restore_to`; verify SHA-256; rollback only deletes archive copies |

The Skill never writes to the original tree. If the filesystem is read-only, the
Skill can still inventory and hash; it reports the archive write failure rather
than pretending the archive exists.

## Contract and validation failures

- Unknown contract key: null placeholder + `unmapped`; the original contract is
  still echoed byte-for-byte in structure.
- `validate.py` finds a missing archive object or hash mismatch: exit 1 and
  write `validation.ok = false`; do not delete the failing row.
- A validator warning (for example a group-level locator) is kept in
  `validation.json`; warnings are not suppressed by editing the result.

## What is never done

- No file is deleted, moved, renamed or rewritten.
- No checksum, metadata value, version number, date or count is invented.
- No "all files processed" claim when any file is unreadable or any conflict is
  open.
- No network call, credential, cloud API or hidden benchmark score.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.