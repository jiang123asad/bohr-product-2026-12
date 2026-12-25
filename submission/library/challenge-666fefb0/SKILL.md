---
name: research-library-organizer
description: Forensically inspect a research file library across all 6 required dimensions (file types, metadata, directory hierarchy, byte/identifier/title duplicates, version lineage & administrative notes, POSIX permissions & provenance), classify and tag every item from actual file contents, generate deterministic collision-free filenames, materialize a clean reversible organized_library/ directory tree with an executable rollback script and operations log, and independently audit every hash, mapping, and output_contract field. Triggers include 文献分类, 自动分类, 批量重命名, 命名模板, 去重, 预印本与正式版, 版本差异, 资料管理, 标签归一, 目录整理, 文献归档, 回滚, classify papers, file organization, deterministic naming, duplicate detection, version lineage, library cleanup.
---

# Research Library Classification, Naming, Deduplication & Reversible Materialization

An agent-assisted, forensic-grade library organizer for finite research repositories. Unlike advice-only prompts or shallow filename heuristics, this Skill reads the **actual contents** of every readable file (PDF via PyMuPDF/pdftotext/pypdf + OCR fallback, DOCX/XLSX, Markdown, JSON, CSV, BibTeX/RIS, administrative version notes), covers all **6 mandatory governance dimensions**, **actually materializes** the organized directory hierarchy under `/app/output/organized_library/` (never mutating `/input/`), emits a runnable reversible `rollback_and_apply.py` + `operations_log.jsonl`, and independently audits every SHA-256 hash, quote, and `output_contract` field.

## Core Execution Workflow (Follow in Exact Order)

```bash
SKILL_DIR=/skills/weekly-skill
```

### Step 1: One-Shot Forensic Intake (Reads ALL Files + Parses `output_contract`)

```bash
python3 "$SKILL_DIR/scripts/intake.py" \
  --input /input --work /app/work --out /app/output \
  --challenge-id challenge-666fefb0 intake
```

Immediately read `/app/work/briefing.md` and `/input/case.json` (and `/input/task.md` if present). Then inspect the actual extracted text of all readable documents in one batch:

```bash
python3 "$SKILL_DIR/scripts/intake.py" --work /app/work dump --max-chars 5000
```

For longer documents or specific metadata/version notes, use:
```bash
python3 "$SKILL_DIR/scripts/intake.py" --work /app/work read F001 --start 1 --end 180
python3 "$SKILL_DIR/scripts/intake.py" --work /app/work find "version" --limit 20
```

**Mandatory forensic rules:**
- NEVER guess author, year, DOI, journal, or version status from a filename alone — verify from extracted text or administrative version notes. Leave genuinely missing fields as `null` and log them under `missing_metadata`.
- Explicitly inspect **permissions, symlinks, unreadable/encrypted PDFs, garbled encodings, aliases, and administrative version notes** (`v1`/`v2`, preprint vs published, erratum/supplement, superseded drafts).

### Step 2: Semantic Classification & Version-Lineage Plan (`/app/work/plan.json`)

Write `/app/work/plan.json` combining your semantic reading of the actual documents with the deterministic inventory from `/app/work/inventory.json`. Include:

```json
{
  "case_id": "<exact case_id from /input/case.json>",
  "naming_template": "{year}_{first_author}_{short_title}",
  "taxonomy": {
    "types": ["journal_article", "preprint", "conference_paper", "review", "thesis", "dataset", "supplement", "protocol", "admin_note", "code", "note", "unknown"],
    "statuses": ["published", "preprint", "in_press", "superseded", "draft", "restricted", "corrupted", "unknown"],
    "topics": ["<domain topics derived from case/materials>"]
  },
  "records": [
    {
      "record_id": "R001",
      "file_id": "F001",
      "rel_path": "raw/paper_a.pdf",
      "file_type": "journal_article",
      "publication_status": "published",
      "topic_primary": "<controlled topic>",
      "tags": ["<normalized-tag-1>", "<normalized-tag-2>"],
      "target_subdir": "<category/subdir>",
      "metadata": {
        "title": "<exact title from file or null>",
        "authors": ["<Author 1>"],
        "first_author": "<surname or CJK full name or null>",
        "year": 2024,
        "journal_or_venue": "<venue or null>",
        "doi": "<normalized doi or null>",
        "arxiv_id": null,
        "version_label": "published_v2"
      },
      "work_group_id": "W001",
      "version_role": "canonical | preprint_version | superseded_version | exact_duplicate | supplement | standalone",
      "duplicate_of": null,
      "classification_basis": "Why this type/topic/version was chosen",
      "evidence": [
        {"file_id": "F001", "page": 1, "line_start": 1, "line_end": 5, "quote": "<exact verbatim substring from text_cache>"}
      ],
      "permission_and_access": "readable | restricted | encrypted | corrupted | missing_text_layer",
      "action": "organize_primary | archive_duplicate | archive_superseded | quarantine_unreadable | skip_restricted",
      "notes": ""
    }
  ],
  "contract_overrides": {
    "<any extra top-level key required by output_contract>": "<exact typed value>"
  },
  "uncertainty": [
    {"record_id": "...", "kind": "missing_metadata | version_ambiguity | ocr_caveat | permission_restricted | unreadable", "detail": "..."}
  ]
}
```

**Critical classification & deduplication rules:**
1. **All 6 Governance Dimensions MUST be complete**: (1) File type (`file_type`, MIME/ext), (2) Metadata fields (verbatim or `null`, never fabricated), (3) Directory hierarchy (`source_dir` -> `target_subdir`), (4) Duplicate files (exact SHA-256 + DOI/arXiv/PMID + near-identical title/author/year), (5) Version lineage (canonical published > in_press > preprint > draft; administrative version notes explicitly linked), (6) Permissions & provenance (`permissions_octal`, `readable`, `source_origin`, aliases).
2. **Version vs Duplicate Integrity**: NEVER delete duplicates or superseded versions. Put the canonical version under `organized_library/<target_subdir>/<std_name>`, put duplicates/superseded versions under `organized_library/_archive_versions/<std_name>-<role>-<id>.<ext>` with `duplicate_of` pointing directly to the canonical `record_id`, and put unreadable/restricted/corrupted items in the `skipped_or_quarantined` ledger (never marking failed items as completed!).
3. **Controlled Tag Normalization**: Lowercase/NFKC, merge synonyms (e.g., `ML`/`machine learning`/`机器学习` -> `machine-learning`), keep <= 8 concise tags per record, and preserve a raw->normalized tag table.
4. **Honest `output_contract` Completion**: Check `/app/work/briefing.md` for every key declared in `/input/case.json`'s `output_contract`. Populate EVERY required key via `contract_overrides` (or standard fields mapped by `run.py`) with exact, non-placeholder, verified values!

### Step 3: Materialize Organized Library, Rollback Script & Deliverables

```bash
python3 "$SKILL_DIR/scripts/run.py" \
  --input /input --work /app/work --out /app/output \
  --plan /app/work/plan.json
```

(If running on a JSON-only case without a prior agent `plan.json`, `run.py` automatically falls back to a deterministic metadata/hash/file-content organizer so a valid deliverable is always produced, marked `status: "partial"`.)

What `run.py` deterministically builds and verifies under `/app/output/`:
- `organized_library/` — **actually materialized** directory hierarchy with standardized, collision-free filenames (copied from `/input/` without modifying `/input/`, verified byte-for-byte via SHA-256!)
- `rollback_and_apply.py` — standalone, idempotent, zero-dependency Python script supporting `--verify`, `--rollback`, and `--apply-plan` using SHA-256 checksums!
- `result.json` — complete machine-readable result containing `case_id`, all `output_contract` fields at top level, 6-dim manifest, duplicate/version groups, rename map, skipped/failed recovery ledger, sources, uncertainty, and change records
- `manifest_6dim.csv` — complete 6-dimension table for every input file/record
- `rename_map.csv` — exact `old_path -> new_path`, `action`, `source_sha256`, `dest_sha256`, `collision_resolved`
- `duplicates_versions.csv` — canonical vs duplicate/superseded version lineage table
- `taxonomy.json` — effective controlled taxonomy & naming template
- `review.md` — concise human-readable audit report covering all 6 dimensions, exceptions, and rollback usage

### Step 4: Independent Forensic Audit (MUST Pass Before Finishing)

```bash
python3 "$SKILL_DIR/scripts/validate.py" \
  --input /input --work /app/work --out /app/output
```

`validate.py` independently verifies:
- `case_id` and 100% of `output_contract` keys & types;
- 100% input file/record coverage (every item either materialized with matching pre/post SHA-256 or explicitly recorded in `skipped_or_quarantined`);
- Collision-free, OS-safe filenames and bijective `rename_map.csv`;
- Disjoint, acyclic duplicate/version groups with canonical pointers;
- Verbatim quotes against `/app/work/text_cache/`;
- `rollback_and_apply.py --verify` passes with 0 hash mismatches;
- Copies `/app/work/operations.jsonl` to `/app/output/operations.jsonl` and writes `/app/output/audit_report.json`.

If `validate.py` reports any error or warning, fix `/app/work/plan.json`, rerun `run.py` and `validate.py` until `ok: true` with 0 errors.

## Failure Modes & Recovery Guarantees

| Anomaly | Guaranteed Handling |
|---|---|
| Missing `title` / `author` / `year` | Leave field `null`; filename degrades cleanly to `undated` / `anon` / `untitled`; flagged in `missing_metadata` |
| Encrypted / corrupted PDF or unreadable file | Never crash or fabricate; logged in `skipped_or_quarantined` with exact reason & recovery step; `status: "partial"` |
| Scanned PDF without text layer | Automatic `pdftoppm` + `tesseract` OCR fallback when installed; otherwise quarantined with `missing_text_layer` |
| Permission-restricted file | Detected via `os.stat`/`os.access` and metadata flags; preserved in 6-dim manifest under `permissions_and_access`, not silently copied |
| Filename collision or illegal characters | Strip `\/:*?"<>|` and control chars; deterministic `-<record_id>` suffix; logged in `rename_map.csv` |
| Empty input directory / zero records | Emit valid `status: "empty"` result and empty CSV headers without inventing items |
| Re-running on same output directory | Fully idempotent; existing checksummed outputs are reconciled without data loss |

## Self-Test (Synthetic Fixtures Only)

```bash
python3 -B "$SKILL_DIR/scripts/selftest.py"
```
