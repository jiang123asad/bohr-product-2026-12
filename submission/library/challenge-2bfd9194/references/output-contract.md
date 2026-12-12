# Output contract — `result.json` and artifacts

`scripts/run.py` always writes `/app/output/result.json`, even when the input is
missing or empty. The file is UTF-8 JSON, pretty-printed, with a final newline.

## Top-level fields

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | copied from `case.json`; never empty |
| `challenge_id` | string | constant `challenge-2bfd9194` |
| `status` | enum | `ok`, `partial`, `empty`, `error` |
| `output_contract` | any | **verbatim** copy of `case.json.output_contract`, else `null` |
| `summary` | string | counts and what was produced |
| `files` | array | one object per input file, exactly once |
| `version_chains` | array | `chain_id`, `version_key`, `file_ids`, `latest_file_id`, `ordering_basis`, `differences` |
| `duplicates` | array | `duplicate_group`, `basis`, `canonical_id`, `member_ids`, `keeper`, `archive_only`, `reason` |
| `conflicts` | array | `conflict_id`, `type`, `severity`, `file_ids`, `field`, `values`, `message`, `locator`, `status`, `resolution` |
| `archive` | object | layout, immutable flag, originals-untouched flag, objects, checksum path, retention, access |
| `restore` | object | plan path and rollback scope |
| `counts` | object | files, unique_by_sha256, duplicate_groups, duplicate_files, version_chains, versioned_files, conflicts, open_conflicts, unreadable, total_bytes |
| `metadata_sidecars` | string | path pattern and count |
| `outputs` | object | relative paths of the main artifacts |
| `evidence` | array | `{claim, source, locator}` |
| `uncertainty` | array | honest limitations of this run |
| `missing` | array | metadata fields absent across the snapshot |
| `sources` | array | `{path, sha256, status}` for every input file |
| `change_records` | array | `{at, action, version}` |
| `validation` | object | `{ok, errors}` — rewritten by `validate.py` |
| `contract_compliance` | object | `preserved`, `mapped`, `unmapped`, `nulled` |

If `output_contract` is a mapping, every key is echoed. Recognised aliases are
filled at the top level (`inventory -> files`, `archive_manifest -> archive`,
`restore_plan -> restore`, `conflict_log -> conflicts`). Unknown keys get a
`null` placeholder and an entry in `contract_compliance.unmapped`. The original
contract object is never edited.

## `files[]`

```json
{
  "file_id": "F001",
  "path": "drafts/notes_v1.md",
  "name": "notes_v1.md",
  "ext": "md",
  "kind": "manuscript",
  "size_bytes": 412,
  "sha256": "64 lowercase hex",
  "text_sha256": "64 lowercase hex or null",
  "text_method": "text/utf-8",
  "text_error": null,
  "status": "ok | partial | unreadable",
  "metadata": {"title": "...", "authors": ["..."], "year": 2024,
               "doi": null, "venue": null, "project": "...", "instrument": null,
               "version_label": "1", "status": null, "tags": []},
  "metadata_provenance": {"year": {"source": "declared", "locator": "..."}},
  "profile": {"chars": 412, "words": 61, "lines": 14},
  "version_key": "notes",
  "version_label": "1",
  "modified_at": "2024-01-10T09:00:00Z",
  "declared_sha256": null,
  "version_chain": "V001",
  "version_rank": 1,
  "is_latest": false,
  "supersedes": null,
  "superseded_by": "F002",
  "duplicate_of": null
}
```

`source_path` (absolute) is present in the working object but `path` is the
portable key. A metadata value is `null` when no supplied source provides it.

## Archive object

```json
{
  "file_id": "F001",
  "archive_path": "archive/2024/manuscript/notes_v1__1a2b3c4d.md",
  "source_path": "drafts/notes_v1.md",
  "sha256": "...",
  "size_bytes": 412,
  "year": 2024,
  "kind": "manuscript",
  "retention_years": 10,
  "access_scope": "project team",
  "immutable": true,
  "copy_sha256": "...",
  "verified": true
}
```

Invariants:

1. `sha256 == copy_sha256` and both equal the source hash.
2. `archive_path` is unique across objects.
3. Every object appears in `archive/SHA256SUMS`.
4. No object path escapes `/app/output/archive`.

## Sidecars

`metadata/<file_id>.json`:

```json
{"file_id": "F001", "path": "drafts/notes_v1.md",
 "sha256": "...", "text_sha256": "...",
 "metadata": {}, "provenance": {},
 "extracted_by": "challenge-2bfd9194 v1.0.0", "warnings": []}
```

Sidecars are evidence, not a second source of truth: the manifest and
`result.json` carry the same values.

## Exit codes

| Script | 0 | non-zero |
|---|---|---|
| `run.py` | result written (including `empty`/`partial`) | 2 = missing/invalid case |
| `validate.py` | no structural errors | 1 = at least one structural error |
| `selftest.py` | `SELF-TEST PASS` | 1 = `SELF-TEST FAIL` with reasons |

Warnings in `validation.json` are not errors; they mark claims that need a human
look (for example a conflict locator that is only group-level).
