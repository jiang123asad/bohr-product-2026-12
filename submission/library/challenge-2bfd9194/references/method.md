# Method — ingestion, versioning, archiving

This document is the decision manual behind `scripts/run.py`. It is normative:
when the code and this document disagree, the code is the bug.

## 1. Inventory

1. Walk `/input` recursively. Skip hidden entries, `case.json`, `task.md`,
   `metadata.json` and `*.meta.json` (sidecars), and symlinks.
2. Every regular file gets a sequential `file_id` (`F001`, `F002`, ...) after
   sorting by lower-cased relative POSIX path. Ids are stable for the same
   snapshot.
3. Record `size_bytes`, extension, kind, raw SHA-256, text SHA-256 (text only),
   extraction method, extraction error, and a text profile (chars/words/lines).
4. A declared file that is absent from disk is listed in `missing`; it is never
   materialised as an empty placeholder.

## 2. Metadata

### Field priority

| Rank | Source | Example locator |
|---|---|---|
| 1 | `case.json` declared record | `case.json.files[3].title` |
| 2 | sidecar `metadata.json` or `<name>.meta.json` | `sidecar:drafts/notes_v1.md.meta.json` |
| 3 | document front matter / first heading / first 40 lines | `content:drafts/notes_v1.md:first40lines` |
| 4 | filename | `filename:drafts/notes_v1.md` |
| 5 | no value | `null` (field listed in `missing`) |

### Recognised fields

`title`, `authors`, `year`, `doi`, `venue`, `project`, `instrument`,
`version_label`, `status`, `tags`. Aliases are resolved case-insensitively.
Years are four-digit values in 1900–2099. DOIs are normalised by stripping
`https://doi.org/` and lower-casing. Authors split on `;`, `；`, or (when no
semicolon) `,` / ` and `.

### Conflict rules

| Comparison | Conflict threshold | Severity |
|---|---|---|
| declared `sha256` vs recomputed | any difference | critical |
| declared year vs filename year | unequal, both present | major |
| declared title vs document H1 | similarity < 0.60 | minor |
| duplicate members with different DOI/year | any difference | major |
| same version label twice | duplicate label | major |
| same `modified_at` twice | duplicate timestamp | minor |
| text extraction failed | any error | major |

Conflicts are additive. A resolution sets `status` to `resolved` or
`needs_review` and records `resolution`, `note`, `resolved_by: agent`; it does
not rewrite the underlying file row.

## 3. Version chains

### Candidate key

Starting from the filename stem: NFKC + lower-case; remove a trailing `(n)` or
`[n]`; remove `copy`/`副本`/`拷贝`; remove `vN`, `verN`, `version N`; remove
`final`, `draft`, `revised`, `修订`, `终稿`, `修改稿`; remove trailing
`YYYY-MM-DD`/`YYYY_MM_DD`; keep only letters, digits and CJK. Keys shorter than
4 characters never start a chain.

### Membership test

All members must share the key; at least one of:

- normalised text hash equality (for text files), or
- pairwise text similarity >= 0.55, or
- identical extension.

This is deliberately conservative. A false merge destroys provenance; a missed
merge leaves two rows, which is recoverable.

### Ordering

1. If every member has a numeric `version_label`, sort by that number.
2. Otherwise sort by declared `modified_at` (ISO strings sort correctly).
3. Tie-break by lower-cased path.
4. Byte-identical copies are excluded from the chain; the representative is the
   member with a version label, then a timestamp, then the shortest path.

### Diff record

For each adjacent pair, compute `difflib.SequenceMatcher.ratio()` on up to
200,000 characters, count added/removed lines from a unified diff, report the
word delta and the first changed line. The locator is
`<current path>#whole-file`. Similarity is `null` when either side has no text.

## 4. Duplicates

| Basis | Test | Notes |
|---|---|---|
| `sha256` | identical 64-hex digest | strongest; canonical = first sorted path |
| `normalized_text_sha256` | identical text digest, different raw digest | line-ending / trailing-space copies |
| `near_text>=0.97` | same ext, size within max(64 B, 5%), ratio >= 0.97 | reported as near, not exact |

A file can belong to at most one duplicate group. Canonical selection is
deterministic. Non-canonical members are kept in `files`, linked with
`duplicate_of`, and marked `archive_only` in the group. Nothing is deleted.

## 5. Archive and restore

- Layout: `archive/<year>/<kind>/<slug>__<sha256:8><ext>`.
- `year`: metadata year, else `undated`. `kind`: dataset, manuscript, protocol,
  code, figure, supplement, archive, metadata, pdf, other.
- Copy bytes with `shutil.copyfile`; re-hash the destination; abort on mismatch.
- `SHA256SUMS` is sorted by archive path and lists every object.
- `restore_plan.json` contains one item per file: archive source, original
  destination, checksum, verification rule.
- Rollback only removes the generated `archive/`. Originals are never opened for
  writing by this Skill.

## 6. Determinism

For the same input snapshot, the following are byte-stable: file ids and order,
hashes, metadata, version chains, duplicate groups, archive paths and object
bytes, manifest rows, and validation counts. Only `change_records[].at` reflects
the actual run time. Two runs are compared in `selftest.py`.

## 7. Boundary cases

| Case | Decision |
|---|---|
| Two files, same name, different folders, different content | separate ids; no duplicate; no merge |
| Same base name, unrelated content, same extension | chain membership requires similarity >= 0.55, so no chain |
| A "final" file older than a "draft" by timestamp | ordering records the timestamp and flags the label/timestamp conflict if labels collide |
| A copy with a new name but identical bytes | duplicate group, `duplicate_of` set |
| A scanned PDF with no text layer | hashed, archived, `unreadable`, `partial` |
| A file marked `unreadable: true` in the case manifest | hashed, archived, `unreadable` text; not skipped |
| Empty folder | `status: empty`; no archive objects |
| Contract asks for a field this Skill does not produce | null placeholder + `unmapped` entry |
