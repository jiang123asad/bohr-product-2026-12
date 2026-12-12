# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` and `examples/fixtures/` are invented solely to test
the pipeline. Every person, project, DOI and value is synthetic.

## Expected `result.json`

- `case_id`: `SYN-INGEST-001`
- `status`: `partial` (one unreadable raw export and open conflicts)
- `counts.files`: 7
- `counts.unique_by_sha256`: 6
- `counts.duplicate_groups`: 1
- `counts.version_chains`: 1
- `counts.conflicts`: 2 (a declared-hash mismatch and an unreadable file)
- `output_contract`: exact copy of the object in `mini_case.json`
- `contract_compliance.unmapped`: `["reviewer_notes"]`

## Version chain

```
V001  notes_v1.md -> notes_v2.md   latest = notes_v2.md
```

`notes_v2_copy.md` is byte-identical to `notes_v2.md`; it is a duplicate, not a
third version, so it carries `duplicate_of` and is excluded from the chain.

## Duplicate group

```
D001  basis=sha256  canonical=notes_v2.md  members=[notes_v2.md, notes_v2_copy.md]
```

## Conflicts

| Type | Severity | Why |
|---|---|---|
| `hash_mismatch` | critical | `raw_signal.txt` declares an all-`deadbeef` SHA-256 that does not match |
| `unreadable_file` | major | the file is marked `unreadable: true` in the input manifest |

Both remain `open` in the prepare stage. A `decisions.json` entry can resolve
one; unresolved entries keep `status: partial`.

## Archive

Seven objects under `archive/<year>/<kind>/...`, each with a `copy_sha256` equal
to the source `sha256`. `archive/SHA256SUMS` lists all seven.

## What this example does not prove

It does not prove correctness on a real research library, does not test a real
PDF, and does not measure a gain over a baseline agent. Those require the
platform's fixed cases.
