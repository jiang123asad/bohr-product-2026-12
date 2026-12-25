---
name: annotation-distill-retrieve
description: Run the complete annotation-to-knowledge pipeline over PDFs (native embedded highlights/underlines/margin notes/ink + OCR fallback), DOCX comments, Zotero/Pyzotero JSON/CSV exports, and Markdown notes; preserve exact page/bbox/color/type anchors without flattening; verify quotes against real document text to catch anchor drift; cover all 6 library governance dimensions (file types, metadata, directory hierarchy, duplicate copies, version differences, permissions & provenance); distill annotations into structured typed research notes (problem/method/finding/reusable_takeaway/open_doubt); build an explainable bounded knowledge graph; and deliver a standalone runnable query_annotations.py CLI plus independent audit. Triggers include 阅读批注, 批注提取, 批注整理, 知识沉淀, 高亮整理, 页边批注, 手写标记, 笔记结构化, 知识关联, 批注检索, 锚点校正, Zotero, annotation extraction, structured reading notes, annotation retrieval.
---

# Reading Annotation Extraction, Structured Note Distillation, Knowledge Linking & Retrieval

An agent-assisted, end-to-end annotation distillation Skill. Unlike export-only scripts that ignore PDF binaries or collapse highlights and margin notes into flat text, this Skill extracts annotations from **both** structured exports (JSON/CSV/Zotero/Pyzotero/MD) **and** real document binaries (PDF embedded annotations via PyMuPDF/pypdf + DOCX comments + OCR fallback for scanned pages), audits anchor alignment against real source text, maintains all **6 library governance dimensions**, distills annotations into typed structured notes with verbatim back-links, builds an explainable precision-controlled relation graph, and ships a standalone runnable **`query_annotations.py`** CLI in `/app/output/`.

## Core Execution Workflow (Follow in Exact Order)

```bash
SKILL_DIR=/skills/weekly-skill
```

### Step 1: One-Shot Forensic Intake & Multi-Carrier Annotation Extraction

```bash
python3 "$SKILL_DIR/scripts/intake.py" \
  --input /input --work /app/work --out /app/output \
  --challenge-id challenge-c050aaed intake

python3 "$SKILL_DIR/scripts/run.py" \
  --input /input --work /app/work --out /app/output --stage extract
```

This single sequence:
1. Scans EVERY file in `/input/` (SHA-256, POSIX permissions, byte-duplicate copies, PDF/DOCX/MD/CSV/JSON text extraction with `[P###:L####]` line numbers + OCR fallback when needed).
2. Extracts ALL annotations from:
   - Inline `annotations[]` in `case.json` or standalone `annotations.json` / `.csv` (including Zotero/Pyzotero `item.data` wrappers, `annotationPageLabel`, `annotationPosition`, `annotationSortIndex`, `annotationColor`, `tags` objects)
   - Native embedded PDF annotations (`/app/work/extracted_annotations.json` from `fitz`/`pypdf`) and DOCX comments
   - Markdown/text reading notes when supplied
3. Preserves distinct `annotation_type` (`highlight`, `underline`, `margin_note`, `handwritten`, `note`, `image`, `unknown`), `color`, `page_label`, 1-based `page`, `bbox`, and `sort_index`.
4. Audits every quote against actual extracted document text (`verified_same_page` | `page_quote_mismatch` | `quote_not_found` | `unlocated` | `source_unavailable` | `ocr_verified_caveat`), NEVER silently altering original page anchors!
5. Conservatively merges duplicate annotations across **byte-identical duplicate downloads** while keeping distinct document **versions** (`v1` vs `v2`) and distinct annotation types (e.g., highlight vs margin note) strictly separate!
6. Writes `/app/work/extracted_summary.json` and installs `/app/output/query_annotations.py`.

### Step 2: Inspect Extracted Annotations, Briefing & Source Text

Read `/app/work/briefing.md`, `/app/work/extracted_summary.json`, and inspect source context via:
```bash
python3 "$SKILL_DIR/scripts/intake.py" --work /app/work dump --max-chars 4500
```

### Step 3: Distill Structured Notes, Bounded Relations & Query Answers (`/app/work/notes_plan.json`)

Write `/app/work/notes_plan.json` to add DeepSeek's semantic distillation on top of the verified annotation store:

```json
{
  "case_id": "<exact case_id from /input/case.json>",
  "color_semantics": {
    "yellow": "key_finding",
    "red": "open_doubt_or_limitation",
    "blue": "method_detail"
  },
  "structured_notes": [
    {
      "note_id": "N001",
      "category": "problem | method | finding | reusable_takeaway | open_doubt",
      "title": "<concise atomic note title>",
      "claim": "<structured scientific takeaway strictly supported by source annotations>",
      "annotation_ids": ["A001"],
      "document_id": "D001",
      "document_version": "v2",
      "evidence": [
        {"file_id": "F001", "page": 3, "quote": "<exact verbatim substring from annotation/source>"}
      ],
      "tags": ["normalized-tag-1", "normalized-tag-2"],
      "entities": ["<method/material/dataset/author entity>"],
      "confidence": 0.90
    }
  ],
  "knowledge_links": [
    {
      "link_id": "KL001",
      "source_id": "N001",
      "target_id": "N002",
      "relation_type": "supports | contrasts_with | extends_method | shares_dataset | version_revision",
      "rationale": "<explicit explainable justification — NEVER link merely on one generic keyword>",
      "shared_evidence_basis": ["<specific shared entity/method/study>"]
    }
  ],
  "contract_overrides": {
    "<any extra top-level key required by output_contract>": "<exact typed value>"
  },
  "uncertainty": []
}
```

### Step 4: Finalize Index, Retrieval Results & Independent Audit

```bash
python3 "$SKILL_DIR/scripts/run.py" \
  --input /input --work /app/work --out /app/output \
  --stage finalize --notes-plan /app/work/notes_plan.json

python3 "$SKILL_DIR/scripts/validate.py" \
  --input /input --work /app/work --out /app/output
```

Outputs under `/app/output/`:
- `result.json` (all `output_contract` fields + normalized annotations, structured notes, knowledge graph, 6-dim document manifest, duplicate groups, query retrieval hits & explicit `no_match` diagnostics, uncertainty, sources)
- `annotations_normalized.json`, `structured_notes.json`, `knowledge_graph.json`, `annotation_index.json`
- Standalone runnable **`query_annotations.py`** CLI (supports `--text`, `--tag`, `--entity`, `--document`, `--type`, `--color`, `--page`, `--category`)
- `manifest_6dim.csv`, `tag_map.csv`, `dedup.csv`, `retrieval.csv`, `retrieval.md`
- `operations.jsonl` & `audit_report.json`

Fix any errors or quote mismatches flagged by `validate.py` and re-run until `ok: true`.

## Self-Test (Synthetic Fixtures Only)

```bash
python3 -B "$SKILL_DIR/scripts/selftest.py"
```
