---
name: research-file-ingestion-archiver
description: "Ingest and repair a finite research document library (PDF, DOCX, XLSX, CSV, Markdown, JSON, raw exports), compute SHA-256 content hashes, resolve aliases and administrative version notes, rebuild version chains, detect exact and near duplicates, execute library searches/questions and recovery/index workorders, and emit a verified immutable archive plus standalone search and rollback CLIs without modifying originals. Triggers: 科研资料入库, 资料库管理, 文件版本管理, 版本链, 去重, 别名归并, 归档清单, 元数据清单, 回滚恢复, research file ingestion, version chain, archive manifest, library repair."
---

# Research file ingestion, versioning, indexing and archiving

A deterministic intake, repair, indexing, and immutable archiving workflow for a finite research document library. It reads actual bytes across PDF (`PyMuPDF`/`pdftotext`/`pypdf`), DOCX (`word/document.xml` + `docProps/core.xml`), XLSX, CSV/TSV, JSON/YAML/BibTeX, and text files; resolves aliases and administrative version notes; rebuilds content-verified version chains; answers library search/workorder queries; and emits an immutable SHA-256-verified archive plus standalone search and rollback CLIs — leaving every original file untouched.

## When to use

- Ingesting or repairing a folder/collection of research documents, datasets, drafts, supplements, and instrument exports into a structured, verifiable archive.
- Reconstructing version chains (`supersedes` / `superseded_by` / `is_latest`) from content similarity, version labels, timestamps, aliases, and administrative version notes.
- Answering library search, provenance, alias, duplicate, or recovery workorder questions grounded in actual ingested files.
- Producing a handover manifest (`manifest.csv`, `manifest.json`), per-file metadata sidecars (`metadata/F001.json`), searchable index (`library_index.json` + `search_library.py`), and checksum-verified archive (`archive/SHA256SUMS` + `rollback_archive.py`).

Do not use for: live cloud synchronization, inventing unavailable PDFs or external Zotero/publisher records, or deleting/moving original files under `/input`.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` or `/input/input.json` | yes | `case_id`, optional declared `files`/`documents`/`library`, `aliases`, `version_notes`/`administrative_notes`, `searches`/`questions`/`workorder`, `archive` settings, `output_contract` |
| `/input/task.md` | optional | task workorder instructions and constraints |
| `/input/**` | yes | actual research documents, datasets, drafts, and optional `metadata.json` / `*.meta.json` sidecars |

## Outputs

All outputs are written under `/app/output`:

| File | Purpose |
|---|---|
| `result.json` | unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`) + `files`, `version_chains`, `duplicates`, `aliases`, `administrative_notes`, `workorder_results`, `conflicts`, `archive`, `restore`, `counts`, and 100% of `output_contract` fields |
| `manifest.csv` / `manifest.json` | 1-to-1 file inventory with original path, archive path, SHA-256, permissions, kind, aliases, version chain/rank, duplicate link |
| `metadata/F001.json` ... | per-file metadata sidecars with field-level `{source, locator}` provenance |
| `library_index.json` & `search_library.py` | full-text + metadata + alias + version-aware library index and standalone CLI |
| `archive/` & `archive/SHA256SUMS` | byte-identical content-addressed copies (`archive/<year>/<kind>/<slug>__<sha8><ext>`) verified by SHA-256 |
| `restore_plan.json` & `rollback_archive.py` | verification and non-destructive rollback plan + standalone CLI |
| `inventory.md` | human-readable inventory, version diffs, duplicates, workorder results, and conflict report |

## Mandatory 3-Step Execution Workflow

### Step 1 — Deterministic Ingestion, Indexing, Archiving & Briefing

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage prepare
```

This hashes every file safely, extracts text & metadata across PDF/DOCX/XLSX/text, links aliases & version chains, copies and SHA-256-verifies archive objects, builds `library_index.json`, answers declared searches/questions, writes a complete baseline `/app/output/result.json`, and generates `/app/work/briefing.md`.

### Step 2 — Conflict Review, Workorder QA Refinement & Contract Enrichment

Read `/app/work/briefing.md` (and query `/app/output/search_library.py --index /app/output/library_index.json --query "..."` if deeper snippet lookup is needed). Review open conflicts, administrative version notes, workorder questions/searches, and any case-specific `output_contract` fields. Write `/app/work/enrichment.json`:

```json
{
  "resolutions": [
    {
      "conflict_id": "C001",
      "decision": "keep_declared_metadata",
      "note": "Administrative ledger confirms acquisition year 2024; filename stem carries legacy project tag."
    }
  ],
  "workorder_results": [
    {
      "query_id": "Q01",
      "answer_summary": "Latest canonical protocol is F004 (v2, SHA-256 a1b2c3d4...), superseding F003 (v1).",
      "evidence_locator": "protocols/sop_v2.pdf#p1/¶2"
    }
  ],
  "contract_fields": {},
  "uncertainties": []
}
```

Merge non-destructively (never mutates file hashes or verified archive objects):

```bash
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --enrich /app/work/enrichment.json \
  --stage finalize
```

### Step 3 — Independent Checksum & Contract Validation

```bash
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json

python -B /app/output/rollback_archive.py --out /app/output --verify
```

## Core Rules & Failure Handling

- **Content over Filename**: Exact duplicates are grouped by raw `sha256`; line-ending copies by `normalized_text_sha256`; distinct versions by explicit `supersedes`/admin notes, aliases, stem keys, and content similarity (`>= 0.55`). Same-basename files with different hashes are logged as `basename_collision` and never overwrite each other.
- **No Silent Skips**: Permission-denied (`chmod 000`), corrupt, binary-only, or missing declared files are explicitly logged in `conflicts`, `quarantined`, `missing`, and `uncertainties`, setting `status: partial` rather than falsely claiming `ok`.
- **No Fabricated Records**: Missing metadata fields remain `null` with provenance omitted; external PDFs, private Zotero accounts, or publisher revisions not in `/input` are never invented.
