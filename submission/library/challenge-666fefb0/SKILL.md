---
name: research-library-organizer
description: "Forensically inspect a finite research file library across all 6 governance dimensions (file types, metadata extracted from real contents, directory hierarchy, byte/DOI/title duplicates, version lineage and administrative notes, POSIX permissions and provenance), classify and tag every item using a controlled vocabulary, generate deterministic collision-free filenames, actually materialize a clean reversible organized_library/ directory tree under /app/output/ with a standalone SHA-256 rollback_and_apply.py script and operations.jsonl log, handle any library search or recovery workorders, and pass zero-warning forensic auditing. Triggers include 文献分类, 自动分类, 批量重命名, 命名模板, 去重, 预印本与正式版, 版本差异, 资料管理, 目录整理, 文献归档, 回滚, classify papers, file organization, deterministic naming, duplicate detection, version lineage."
---

# Research Library Classification, Naming, Deduplication & Reversible Organization

Deliver a real, auditable, reversible organization of the supplied research library — never stop at chat-only advice, never guess metadata from filenames, and never mutate `/input/` originals. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract` schema, and deliverables in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake Across All 6 Dimensions (Turns 1–2)

1. Run one-shot forensic intake and compact full-library overview (never touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work summary-all --lines 18
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Inspect full contents, **aliases**, and **administrative version notes** via `toolkit.py read-batch F001 F002 F003 F004 --max-lines 90` and `toolkit.py find`. Never infer authors, years, DOIs, venues, or canonical versions from filenames alone; leave genuinely missing metadata as `null`.

## 2. Six-Dimension Governance, Classification, Naming & Deduplication Rules (See `references/rubric-and-method.md` & `assets/taxonomy.json`)

Cover **all 6 mandatory dimensions** explicitly for every input file/record:
1. **File Types**: Classify accurately (`journal_article`, `preprint`, `conference_paper`, `review`, `thesis`, `dataset`, `supplement`, `protocol`, `admin_note`, `code`, `note`, `unknown`) from actual content.
2. **Metadata Fields**: Extract exact `title`, `authors`, `year`, `journal/venue`, `doi`, `arxiv_id`, `version_label` verbatim from content/metadata; list missing fields honestly under `missing_metadata`.
3. **Directory Hierarchy & Controlled Tags**: Map each item to a clear directory hierarchy (`organized_library/<category>/...`) and normalized controlled tags (lowercase/NFKC, synonym-merged, <= 8 tags/item, raw->normalized map preserved).
4. **3-Tier Conservative Deduplication**:
   - Tier 1: Exact SHA-256 byte match -> `exact_duplicate`.
   - Tier 2: Exact normalized DOI / arXiv ID / PMID -> same work group.
   - Tier 3: Conservative near-identical title + matching first author + year within 2 years -> same work group (never merge distinct studies sharing only a topic).
5. **Version Lineage & Administrative Notes**: Respect explicit administrative version notes first, then canonical priority (`published` > `in_press` > `preprint` > `draft`/`superseded`). NEVER delete duplicates or older versions: place the canonical file in its primary category directory and archive duplicates/preprints/superseded versions under `organized_library/_archive_versions/` with `duplicate_of` pointing directly to the canonical ID.
6. **Permissions, Provenance, Aliases & Recovery**: Log POSIX mode (`permissions_octal`), readability, aliases, and source origin. Record encrypted/corrupted PDFs, textless scans, garbled encodings, or permission-restricted files in a `skipped_or_quarantined` ledger with concrete recovery steps — never mark failed items completed. Also execute any search/indexing/recovery questions requested in `/input/task.md` with verbatim back-links!

**Deterministic Collision-Free Naming**:
- Default template (unless `/input/task.md` specifies another): `{year}_{first_author}_{short_title}{ext}` with fallbacks `undated` / `anon` / `untitled`.
- Strip OS-unsafe characters (`\/:*?"<>|`) and resolve collisions deterministically with `-<record_id>` (logged in `rename_map.csv`).

## 3. Materialize Organized Library, Rollback Script & Direct `result.json`

1. Write `/app/work/rename_plan.json` (array of `{file_id, old_rel_path, target_rel_path, action}` covering every readable file) and execute the SHA-256-verified materializer:
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work --out /app/output materialize --map /app/work/rename_plan.json
   ```
   This actually copies every readable file into `/app/output/organized_library/` with pre/post SHA-256 verification, writes `/app/output/rename_map.csv`, and generates standalone idempotent **`/app/output/rollback_and_apply.py`** (`--verify` & `--rollback`).
2. Author `/app/output/result.json` directly with exact `case_id` and **100% of `output_contract` fields** populated cleanly alongside `manifest_6dim.csv`, `duplicates_versions.csv`, `taxonomy.json`, `review.md`, and any case-specific files requested in `/input/task.md`. Attach contiguous verbatim evidence quotes + locators justifying key classifications and version rulings.

## 4. Independent Zero-Warning Audit (Mandatory Before Finishing)

```bash
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
```

This automatically runs `rollback_and_apply.py --verify` (checking 0 SHA-256 mismatches), verifies `case_id`, `output_contract` completeness, verbatim quote grounding, and copies `operations.jsonl` to `/app/output/`. Fix any error or warning until `ok: true` and `zero_warnings: true`.
