---
name: versioned-kb-qa-engine
description: "Build a 6-dimension audited research knowledge base (file types, metadata, directory hierarchy, byte duplicates, version lineage and administrative notes, POSIX permissions and provenance) with a paragraph-and-line indexed store (kb_index.json) and a standalone runnable search_kb.py CLI in /app/output/. Answer multi-file research questions directly in /app/output/result.json matching output_contract with sentence-level verbatim quotes and exact file/version/page/section/paragraph/line back-links, enforce strict version and alias governance, surface conflicts transparently without silent adjudication, abstain honestly with not_in_library when evidence is absent or restricted, and pass zero-warning forensic auditing. Triggers include 科研知识库问答, 带来源引用的问答, 证据回链, 段落定位, 版本引用, 不确定性提示, not_in_library, versioned KB QA, source-linked QA, grounded QA, citation locator."
---

# Versioned & Paragraph-Cited Research Knowledge Base QA

Deliver grounded, version-aware, paragraph-cited answers over a finite research library — plus a complete 6-dimension governance manifest and a standalone runnable `search_kb.py` CLI. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract` schema, and deliverables in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake, 6-Dim Manifest & Runnable Search CLI (Turns 1–2)

1. Run forensic intake, compact corpus overview, and build the versioned paragraph index + standalone runnable `/app/output/search_kb.py` CLI (none of these touch `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work summary-all --lines 18
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work --out /app/output build-kb
   ```
   This builds `/app/output/manifest_6dim.json`, `/app/output/manifest_6dim.csv`, `/app/output/kb_index.json`, and installs **`/app/output/search_kb.py`** covering all **6 mandatory library dimensions**: (1) file types, (2) metadata, (3) directory hierarchy, (4) byte-identical duplicates, (5) version lineage (`active_latest` vs `superseded`), and (6) POSIX permissions & provenance.
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Inspect full source text, **aliases**, and **administrative version notes** via `toolkit.py read-batch` and query deterministically via:
   ```bash
   python3 /app/output/search_kb.py --index /app/output/kb_index.json --query "<terms>" --top-k 8
   python3 /app/output/search_kb.py --index /app/output/kb_index.json --query "<historical query>" --version v1 --include-superseded
   ```

## 2. Version, Alias, Recovery & 4-Tier Uncertainty Protocol (See `references/rubric-and-method.md`)

1. **Administrative Version Notes & Alias Governance**: Read ALL administrative version notes, changelogs, and alias tables in `/input/` BEFORE deciding canonical vs superseded documents — never trust filenames alone. Reconcile aliases explicitly in `manifest_6dim.json` and `result.json`. Execute any requested library recovery/repair/indexing operations cleanly under `/app/output/` (never mutating `/input/`) and log them in `operations.jsonl`.
2. **Sentence-Level Verbatim Back-Links**: Every factual assertion MUST link to a contiguous verbatim quote verified in `/app/work/text_cache/` with exact coordinates (`<file_id>#<version>/p<page>/§<section>/¶<para>/L<start>-L<end>`).
3. **Version Routing Policy**: Default to the latest canonical version and disclose excluded superseded versions explicitly. Cite a superseded version ONLY when explicitly queried or comparing versions, clearly labeling it superseded.
4. **Strict 4-Tier Uncertainty & Abstention Gating**:
   - `answered_verified`: directly supported by verified verbatim quote(s) from the right version(s).
   - `conflicting_evidence`: two credible sources disagree (incompatible numbers or opposite findings) -> quote **BOTH sides verbatim** with locators and `CF###` ID; never silently pick one side.
   - `partial_or_restricted`: relevant file is unreadable, encrypted, scanned without text layer, or permission-restricted -> disclose exact file and access error; never pretend it was read.
   - `not_in_library`: supplied snapshot genuinely lacks support -> **ZERO fabricated citations**, confidence `0.0`, name exact missing concepts and closest checked files/versions.

## 3. Direct Contract Deliverables & Zero-Warning Audit (Mandatory Before Finishing)

1. Author `/app/output/result.json` directly with exact `case_id` and **100% of `output_contract` fields** populated cleanly alongside `manifest_6dim.json`, `manifest_6dim.csv`, `kb_index.json`, `search_kb.py`, `answers.md`, `evidence.csv`, and any case-requested files.
2. Run the independent zero-warning auditor (also runs `search_kb.py --self-check` and verifies every verbatim quote + page + `output_contract` field):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
   ```
   Fix any error or warning and re-run `audit` until `ok: true` and `zero_warnings: true`.
