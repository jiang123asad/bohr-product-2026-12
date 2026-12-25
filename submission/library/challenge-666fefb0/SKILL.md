---
name: research-library-organizer
description: Forensically inspect a finite research file library across all 6 governance dimensions (file types, metadata extracted from actual contents, directory hierarchy, byte/DOI/title duplicates, version lineage & administrative version notes, POSIX permissions & provenance), classify and tag every item using a controlled vocabulary, generate deterministic collision-free filenames, materialize an organized reversible directory tree under /app/output/organized_library/ with a standalone rollback_and_apply.py verification script and operations.jsonl log, and independently audit every hash, mapping, quote, and output_contract field. Triggers include 文献分类, 自动分类, 批量重命名, 命名模板, 去重, 预印本与正式版, 版本差异, 资料管理, 目录整理, 文献归档, 回滚, classify papers, file organization, deterministic naming, duplicate detection, version lineage.
---

# Research Library Classification, Naming, Deduplication & Reversible Organization

Deliver a real, auditable, reversible organization of the supplied research library — never stop at chat-only advice, never guess metadata from filenames, and never delete or overwrite `/input/` originals. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract`, and deliverables specified in `/input/case.json` and `/input/task.md`.

## 1. One-Shot Forensic Intake Across All 6 Dimensions

1. Run the non-destructive forensic intake helper to inspect EVERY file under `/input/` (SHA-256 hashes, POSIX permissions & readability, byte-identical duplicate clusters, sizes, extensions, encoding, and numbered `[P###:L####]` extracted text from PDF/DOCX/XLSX/MD/CSV/JSON + OCR fallback):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Inspect the actual contents of all readable files and **administrative version notes** via `toolkit.py read <file_id> --start 1 --end 140` and `toolkit.py find "<keyword>"`. Never infer authors, years, DOIs, journals, or version precedence from filenames alone; leave genuinely absent metadata as `null`.

## 2. Six-Dimension Governance, Classification, Naming & Deduplication Rules

Cover **all 6 mandatory dimensions** explicitly for every input file/record:
1. **File Types**: Classify accurately (`journal_article`, `preprint`, `conference_paper`, `review`, `thesis`, `dataset`, `supplement`, `protocol`, `admin_note`, `code`, `note`, `unknown`) from actual content and format.
2. **Metadata Fields**: Extract exact `title`, `authors`, `year`, `journal/venue`, `doi`, `arxiv_id`, `version_label` from file text/metadata; log missing fields honestly rather than fabricating them.
3. **Directory Hierarchy & Controlled Tags**: Assign each item to a clear, consistent directory hierarchy (`organized_library/<category>/...`) and normalized controlled tags (lowercase/NFKC, synonym-merged, <= 8 tags/item, raw->normalized map preserved).
4. **Deduplication (3-Tier Conservative Hierarchy)**:
   - Tier 1: Exact byte SHA-256 match -> `exact_duplicate`.
   - Tier 2: Exact normalized DOI / arXiv ID / PMID -> same work group.
   - Tier 3: Conservative near-identical title + matching first author + year within 2 years -> same work group (never merge distinct studies sharing only a topic!).
5. **Version Lineage & Administrative Notes**: Establish canonical priority (`published` > `in_press` > `preprint` > `draft`/`superseded`, respecting explicit administrative version notes). NEVER delete duplicates or older versions: keep the canonical copy in its primary category directory and archive exact duplicates / preprints / superseded versions under `organized_library/_archive_versions/` with `duplicate_of` pointing directly to the canonical ID.
6. **Permissions, Provenance & Exception Recovery**: Record POSIX mode (`permissions_octal`), readability, aliases, and source origin. For encrypted/corrupted PDFs, scanned files without text layers, encoding errors, or permission-restricted files, record exact error reasons and recovery steps in a `skipped_or_quarantined` ledger — never report failed items as completed!

**Deterministic Collision-Free Naming**:
- Default template (unless `/input/task.md` specifies another): `{year}_{first_author}_{short_title}{ext}` with honest fallbacks `undated` / `anon` / `untitled`.
- Strip OS-unsafe characters (`\/:*?"<>|`) and resolve any collisions deterministically by appending `-<record_id>` (logged in `rename_map.csv`).

## 3. Materialize Organized Library, Rollback Tool & Direct `result.json`

1. Write your rename/organization mapping to `/app/work/rename_plan.json` (array of `{file_id, old_rel_path, target_rel_path, action}`), then execute the safe, SHA-256-verified materializer:
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work --out /app/output materialize --map /app/work/rename_plan.json
   ```
   This copies readable files into `/app/output/organized_library/` (verifying pre/post SHA-256 byte identity without modifying `/input/`), writes `/app/output/rename_map.csv`, and generates the standalone idempotent **`/app/output/rollback_and_apply.py`** (`--verify` and `--rollback`).
2. Write `/app/output/result.json` directly matching **100% of `case.json`'s `output_contract` fields** and `case_id`, alongside complete companion tables (`manifest_6dim.csv`, `duplicates_versions.csv`, `taxonomy.json`, `review.md`, and any case-specific files requested in `/input/task.md`). Attach verbatim evidence quotes + locators justifying key classifications and version rulings.

## 4. Independent Forensic Audit (Mandatory Before Finishing)

```bash
python3 /app/output/rollback_and_apply.py --verify
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
```

Confirm both commands return exit code 0 (`ok: true`, 0 hash mismatches, 0 missing `output_contract` fields, 0 unmatched quotes) and that `/app/output/operations.jsonl` and `/app/output/audit_report.json` are present. Fix any flagged issue and re-verify before finishing.
