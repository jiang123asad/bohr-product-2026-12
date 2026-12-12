---
name: research-file-ingestion-archiver
description: Ingest a finite research file collection, compute stable SHA-256 content hashes, rebuild version chains from content and declared timestamps, detect byte-identical and near-identical duplicates, extract metadata with per-field provenance, write metadata sidecars and a manifest, and produce a verified immutable archive plus restore/rollback record without moving or deleting originals. Use for research data-library intake, version reconstruction, duplicate cleanup planning, archive packaging, and handover manifests. Triggers include 科研资料入库, 文件版本管理, 版本链, 去重, 归档清单, 文件哈希, 元数据清单, 回滚, research file ingestion, version chain, archive manifest, duplicate detection, restore plan.
---

# Research file ingestion, versioning and archiving

A deterministic intake pass for a finite snapshot of research files. It reads
the actual bytes, never trusts a filename alone, and leaves every original in
place. The output is a reviewable manifest, a version map, a duplicate map, a
conflict log, and an archive whose objects can be verified against SHA-256.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task provides a folder or a list of research files and asks to:

- take a batch into a research data library and prove that ingestion was faithful;
- rebuild "which file supersedes which" for drafts, analysis scripts or datasets;
- find duplicate downloads and distinguish a copy from a new version;
- fill a metadata list from filenames, sidecars and document front matter while
  preserving where each field came from;
- produce an archive package, handover manifest, retention/access note, and a
  restore or rollback procedure.

Do not use for: reading the scientific content of papers, judging whether a
result is correct, live cloud upload, or deleting/renaming the user's originals.
Those are separate tasks; this Skill only writes new outputs under `/app/output`.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `case_id`, optional `files[]` declared metadata, optional `archive` settings, optional `output_contract` |
| `/input/task.md` | no | task-specific instructions; copied into the result summary context |
| files under `/input/**` | yes | the actual research files; all regular non-hidden files are inventoried |

Schema variability: declared records may live under `files`, `documents`,
`items`, `materials`, `library` or `file_manifest`; paths may use `/` or `\`.
Field aliases for title, authors, year, DOI, project, instrument and version are
resolved in `scripts/run.py`. A missing field stays `null`; it is never guessed
from memory. `metadata.json` and `*.meta.json` are treated as sidecars, not as
research files.

## Outputs

All outputs are written under `/app/output`:

| File | Purpose |
|---|---|
| `result.json` | machine-readable result: files, metadata, version chains, duplicates, conflicts, archive, counts, sources, uncertainty, contract echo |
| `manifest.csv` / `manifest.json` | one row per input file with original path, archive path, SHA-256, text hash, size, kind, version rank, duplicate link |
| `metadata/F001.json` ... | per-file metadata sidecar with field provenance and warnings |
| `archive/` | byte-identical copies at `archive/<year>/<kind>/<slug>__<sha8><ext>` |
| `archive/SHA256SUMS` | checksums for every archived object |
| `restore_plan.json` | restore order, verification steps, rollback scope |
| `inventory.md` | human-readable inventory, version chains, duplicates, conflicts |

`result.json` keeps `case_id`, `status`, `output_contract` verbatim, `sources`,
`change_records` and `validation` as required by the runtime contract.

## Workflow

The evaluator installs this package at `/skills/weekly-skill`.

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Prepare the full deterministic result

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

This hashes every file, extracts metadata, builds version chains and duplicate
groups, copies verified archive objects, and writes a complete `result.json`
even if no agent judgment is available.

### 2. Review the conflict queue

Read `/app/output/inventory.md` and `/app/output/result.json`. Each conflict has
`conflict_id`, `type`, `severity`, `file_ids`, competing `values`, a `locator`
and `status: open`. For each conflict the agent may write
`/app/work/decisions.json`:

```json
{"resolutions": [
  {"conflict_id": "C001", "decision": "keep_declared_metadata",
   "note": "The instrument export is authoritative for the acquisition year."}
]}
```

Allowed decisions: `keep_declared_metadata`, `accept_extracted_metadata`,
`keep_both_versions`, `archive_only`, `needs_review`. Do not invent a value that
is absent from both sides; use `needs_review`.

### 3. Finalize with the decisions

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage finalize --decisions /app/work/decisions.json
```

The merge changes only conflict status/resolution and adds a change record. It
never changes a stored hash, archive object or original file.

### 4. Validate independently

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit 0 means no structural errors. The validator re-hashes every source file and
archive object; it does not trust the manifest.

### 5. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

Uses `examples/mini_case.json` and `examples/fixtures/`; both are synthetic.

## Method and rubric

### Stable content identity

- `sha256` is computed over the raw bytes, streamed in 1 MiB chunks. It is the
  identity used for archive paths and exact duplicates.
- `text_sha256` is computed over UTF-8 text after newline normalisation,
  trailing-space removal and one final newline. It catches copies that differ
  only in line endings; it is never used as a substitute for `sha256`.
- An empty or unreadable file still gets a raw hash. It is never skipped
  silently: `status` becomes `partial` and a conflict records why.

### Metadata and provenance

Field priority is `declared (case.json)` > `sidecar` > `document content` >
`filename` > `null`. Each populated field stores `{source, locator}`. A
filename-only title is marked `filename_stem`, not presented as bibliographic
truth. Contradictions between declared and extracted values become conflicts
rather than silent overwrites.

### Version chains

1. Candidate key = filename stem after removing copy markers, `vN`/`verN`,
   `final`/`draft`/`修订`, and trailing dates.
2. A group is accepted only if at least two files share the key **and** either
   their text similarity is >= 0.55, their normalised text hash matches, or
   their extensions match. This prevents `data.csv` and `data2.csv` from being
   merged merely because the stems look similar.
3. Byte-identical copies are duplicate records, not versions; one representative
   enters the chain.
4. Order is by numeric version label when every member has one, then by declared
   `modified_at`, then by path. Without labels, `modified_at` is primary.
5. Adjacent versions get a diff record: similarity, lines added/removed, word
   delta, first changed line and a locator.
6. If two members share a label or timestamp, `version_branch` /
   `version_timestamp_collision` is reported; the chain is not silently ordered.

### Duplicates

| Basis | Rule | Canonical |
|---|---|---|
| `sha256` | byte-identical | earliest path in sorted order |
| `normalized_text_sha256` | same text after normalisation | earliest path |
| `near_text>=0.97` | same extension, size within 5%, text similarity >= 0.97 | first by path |

Copies are not deleted. Every member keeps its `file_id`; non-canonical members
carry `duplicate_of` and `archive_only`. The duplicate group records
`canonical_id`, `member_ids`, `keeper` and the reason.

### Archive and restore

- Archive path: `archive/<year>/<kind>/<slug>__<sha256:8><ext>`; `year` is the
  metadata year or `undated`; collisions get a numeric suffix.
- Every copy is re-hashed after copying and must equal the source hash; a
  mismatch raises a hard error rather than producing a false manifest.
- `archive/SHA256SUMS` is the independent checksum list.
- `restore_plan.json` maps each archived object back to its original path and
  states that originals were never moved. Rollback deletes only the generated
  archive; originals are read-only inputs.

### Status rules

| Status | Condition |
|---|---|
| `ok` | all files hashed/extracted or legitimately binary-with-hash, no open conflict |
| `partial` | any unreadable file, open conflict, or unresolved version ambiguity |
| `empty` | no files under `/input` |
| `error` | `case.json` missing or invalid |

An unsupported binary (e.g. a raw instrument format) is `partial`, never `ok`,
even though its bytes are archived.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing/invalid | `status: error`, message with the path, no fabricated files |
| A declared path does not exist | list it in `missing`; do not create a placeholder file |
| Unreadable/binary file | raw hash + archive copy; `text_error`; conflict `unreadable_file`; status `partial` |
| Declared hash mismatch | `critical` conflict `hash_mismatch`; never overwrite the declared value |
| Same name, different content | separate file ids; version/duplicate decision uses content, not name |
| Same content, different name | one duplicate group; both rows retained |
| Timestamp missing | order by version label then path; record the basis |
| Permission denied while reading | record `cannot read` and the path; do not claim ingestion |
| Archive copy mismatch | stop with an error; do not write a success manifest |
| Output contract unknown key | echo verbatim, set a `null` placeholder, list it in `contract_compliance.unmapped` |

## Limits

- It processes a **finite snapshot**; it does not watch folders, sync a cloud
  drive, or claim that no other copies exist elsewhere.
- Near-duplicate detection is conservative and text-based; scanned PDFs without
  a text layer cannot be compared by text.
- PDF/DOCX extraction is optional (`pypdf`, built-in zip XML). Without the
  optional dependency, such files are hashed and archived but marked
  `unreadable` for text purposes — honestly, not silently.
- Metadata extraction is rule-based. `null` means "not found in the supplied
  material", not "does not exist".
- It does not judge scientific validity, retention compliance, or legal access
  scope; those need a human policy decision.
- No network, credentials, database, or external service is used.

## Minimal example (synthetic — not a formal case answer)

```bash
python /skills/weekly-skill/scripts/run.py \
  --input "/skills/weekly-skill/examples/mini_case.json" \
  --out /tmp/ingest_out
```

The synthetic snapshot has 7 files: two drafts of one note, an exact copy of
draft 2, a dataset with a sidecar, a paper with YAML front matter, a Chinese
lab note, and an unsupported raw export. Expected: one 2-file version chain
(`notes_v1 -> notes_v2`), one byte-identical duplicate group, a `hash_mismatch`
conflict for the declared checksum, an `unreadable_file` conflict for the raw
export, `status: partial`, and 7 verified archive objects. See
`examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py          ingest, version, dedup, archive, restore plan
scripts/validate.py     independent hashes, coverage, chains, contract
scripts/selftest.py     synthetic end-to-end test
scripts/skillkit.py     shared text/hash/result helpers
references/method.md
references/output-contract.md
references/failure-modes.md
examples/mini_case.json
examples/fixtures/
examples/expected.md
```

Version 1.0.0. Python 3.10+; standard library only (`pypdf` optional for PDFs).
