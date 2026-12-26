---
name: research-file-ingestion-archiver
description: "Ingest and repair a finite research document library (PDF, DOCX, XLSX, CSV, Markdown, JSON, raw exports), compute SHA-256 content hashes, resolve aliases and administrative version notes, rebuild version chains, detect exact and near duplicates, execute library searches/questions and recovery/index workorders, and emit a verified immutable archive plus standalone search and rollback CLIs without modifying originals. Triggers: 科研资料入库, 资料库管理, 文件版本管理, 版本链, 去重, 别名归并, 归档清单, 元数据清单, 回滚恢复, research file ingestion, version chain, archive manifest, library repair."
---

# Research File Ingestion, Versioning, Indexing & Immutable Archiving (v3.0 Zero-Clobber)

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

## Mandatory 3-Step Zero-Clobber Execution Workflow

### Step 1 — Non-Destructive Full-Text Ingestion, Indexing & Briefing (`--stage intake`)

Run `--stage intake` first. It hashes every file safely, extracts text & embedded properties across PDF/DOCX/XLSX/BibTeX/text into `/app/work/documents_fulltext.md`, stages SHA-256-verified `archive/` + `library_index.json` + `search_library.py` + `rollback_archive.py`, and generates `/app/work/briefing.md` + `/app/work/enrichment_template.json` **without prematurely writing `/app/output/result.json`**:

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage intake
```

### Step 2 — Full-Text Metadata/Version Curation, Conflict Resolution & Workorder QA

1. Read **both** `/app/work/briefing.md` AND `/app/work/documents_fulltext.md` (and query `/app/output/search_library.py --index /app/output/library_index.json --query "..."` if needed).
2. Verify every ingested document's metadata (`title`, `authors`, `year`, `doi`, `project`, `instrument`, `version_label`, `aliases`), check all administrative version notes to reconstruct exact `version_chains` (`supersedes` order `1..N` and `latest_file_id`), review open `conflicts` (never falsely claim corrupt/unreadable/missing files are clean — keep true corrupt/missing conflicts honestly noted or `"needs_review"` if unresolved, while resolving metadata mismatches with verified evidence), answer every search/question/recovery workorder item with exact passage locators, and populate 100% of custom `output_contract` fields listed in `briefing.md`.
3. Write `/app/work/enrichment.json`:

```json
{
  "summary": "Completed byte-verified ingestion, administrative version-chain reconstruction, alias merging, conflict resolution, and passage-grounded workorder QA.",
  "file_metadata": {
    "F004": {
      "title": "Verified Protocol Title from Document Header",
      "year": 2024,
      "project": "PROJ-2024-09",
      "version_label": "v2.0",
      "aliases": ["legacy_protocol_name.pdf"],
      "supersedes_hint": "F003",
      "locator": "protocols/sop_v2.pdf#p1"
    }
  },
  "version_chains": [
    {
      "chain_id": "V001",
      "version_key": "sop_protocol",
      "file_ids": ["F003", "F004"],
      "latest_file_id": "F004",
      "ordering_basis": "Administrative version note + header revision v2.0 supersedes v1.0"
    }
  ],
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
      "answer_summary": "Latest canonical protocol is F004 (v2.0, SHA-256 a1b2c3d4...), superseding F003 (v1.0).",
      "top_file_id": "F004",
      "evidence_locator": "protocols/sop_v2.pdf#p1/¶2"
    }
  ],
  "contract_fields": {},
  "uncertainties": []
}
```

4. Rebuild synchronized manifests, metadata sidecars, search index, and `/app/output/result.json` via `--stage finalize`:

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
