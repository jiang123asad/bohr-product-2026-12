---
name: annotation-distill-retrieve
description: "Run the end-to-end reading annotation extraction, structured note distillation, explainable knowledge linking, and reproducible retrieval pipeline across PDFs (native embedded highlights/underlines/margin notes/ink plus OCR fallback), DOCX comments, Zotero/Pyzotero JSON/CSV exports, and Markdown notes. Preserve exact page/bbox/color/type anchors without flattening, detect anchor drift against real source pages without mutating originals, cover all 6 library governance dimensions, deliver a standalone runnable query_annotations.py CLI in /app/output/, and pass zero-warning forensic auditing. Triggers include 阅读批注, 批注提取, 批注整理, 知识沉淀, 高亮整理, 页边批注, 手写标记, 笔记结构化, 知识关联, 批注检索, 锚点校正, Zotero, annotation extraction, structured reading notes, annotation retrieval."
---

# Reading Annotation Extraction, Structured Notes, Knowledge Graph & Retrieval

Deliver an auditable, end-to-end annotation-to-knowledge pipeline over the supplied research library — never flattening highlights/underlines/margin notes/handwritten marks, never fabricating missing page anchors, and never losing version boundaries. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract` schema, and deliverables in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake & Multi-Carrier Extraction (Turns 1–2)

1. Run forensic intake, compact corpus overview, and multi-carrier annotation extractor (never touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work summary-all --lines 18
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output extract-annots
   ```
   This hashes and stats every file in `/input/` (all 6 library dimensions), extracts annotations from JSON/CSV/Zotero/Pyzotero exports **and** native PDF/DOCX annotations (with OCR fallback for scanned PDFs), verifies every quote against real source pages (detecting `page_quote_mismatch` without silently overwriting supplied pages!), writes `/app/output/annotations_normalized.json` & `/app/output/annotation_index.json`, and installs standalone runnable **`/app/output/query_annotations.py`**!
2. Read `/input/case.json`, `/input/task.md` (if present), `/app/work/briefing.md`, and `/app/output/annotations_normalized.json`.
3. Inspect full source text, aliases, and **administrative version notes** via `toolkit.py read-batch` / `read` / `find`.

## 2. Four-Stage Distillation & Six-Dimension Governance Protocol (See `references/rubric-and-method.md`)

1. **6-Dimension Library & Version Reconciliation (`manifest_6dim.csv`)**
   - Cover all 6 mandatory dimensions: (1) file types, (2) metadata, (3) directory hierarchy, (4) byte-identical duplicate downloads (merged conservatively by SHA-256), (5) distinct document versions & administrative version notes (v1 vs v2 annotations kept strictly separate!), and (6) POSIX permissions & provenance (aliases reconciled; encrypted/unreadable/restricted files logged honestly).
   - Never merge unlocated (`page: null`) or empty-content annotations, and never merge different annotation types (e.g., highlight vs margin note) even on the same quote.

2. **Anchor Integrity, Color Semantics & Controlled Tag Normalization (`tag_map.csv`, `dedup.csv`)**
   - Preserve `page_label`, 1-based physical `page`, `bbox`/`position`, `sort_index`, `color`, and distinct `type` (`highlight`, `underline`, `margin_note`, `handwritten`, `note`, `image`, `unknown`).
   - Normalize tags via controlled synonym rules (`assets/tag_synonyms.json`), keeping raw->normalized provenance in `tag_map.csv`.
   - Flag `verified_same_page`, `page_quote_mismatch`, `quote_not_found`, `unlocated`, `ocr_verified_caveat`, or `source_unavailable` transparently without guessing missing pages.

3. **Structured Research Note Distillation (`structured_notes.json`)**
   - Distill verified annotations into atomic typed notes (`problem`, `method`, `finding`, `reusable_takeaway`, `open_doubt`), each explicitly back-linked to `annotation_ids`, `document_id`, `document_version`, and a verbatim `quote` + `page` locator verified in `/app/work/text_cache/`.

4. **Explainable Bounded Knowledge Graph & Reproducible Retrieval (`knowledge_graph.json`, `query_annotations.py`, `retrieval.md`)**
   - Build precision-controlled links (`supports`, `contrasts_with`, `extends_method`, `shares_dataset`, `version_revision`) with explicit rationale and shared evidence basis — NEVER link notes solely on one generic shared keyword!
   - Update `/app/output/annotation_index.json` with your finalized `canonical_annotations`, `structured_notes`, and `concepts`, then test retrieval queries via:
     ```bash
     python3 /app/output/query_annotations.py --index /app/output/annotation_index.json --text "<terms>"
     ```
   - Report explicit `no_match` diagnostics and recall/false-positive handling when queries have zero hits.

## 3. Direct Contract Deliverables & Zero-Warning Audit (Mandatory Before Finishing)

1. Author `/app/output/result.json` directly with exact `case_id` and **100% of `output_contract` fields** populated cleanly alongside `manifest_6dim.csv`, `annotations_normalized.json`, `structured_notes.json`, `knowledge_graph.json`, `annotation_index.json`, `query_annotations.py`, `retrieval.md`, and any case-requested artifacts.
2. Run the independent zero-warning auditor (which also executes `query_annotations.py --self-check` and verifies every verbatim quote + page + `output_contract` field):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
   ```
   Fix any error or warning and re-run `audit` until `ok: true` and `zero_warnings: true`.
