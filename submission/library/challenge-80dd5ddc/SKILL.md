---
name: versioned-kb-qa-engine
description: Build a 6-dimension audited research knowledge base (file types, metadata, directory hierarchy, byte duplicates, version lineage & administrative notes, POSIX permissions & provenance) with a paragraph-and-line indexed store (kb_index.json) and a standalone runnable search_kb.py CLI in /app/output/; answer multi-file research questions directly in /app/output/result.json matching output_contract with sentence-level verbatim quotes and exact file/version/page/section/paragraph/line back-links; enforce strict version routing (canonical latest vs explicit historical version); surface conflicts transparently without silent adjudication; and abstain honestly with not_in_library when evidence is absent or restricted. Triggers include 科研知识库问答, 带来源引用的问答, 证据回链, 段落定位, 版本引用, 不确定性提示, not_in_library, versioned KB QA, source-linked QA, grounded QA, citation locator.
---

# Versioned & Paragraph-Cited Research Knowledge Base QA

Deliver grounded, version-aware, paragraph-cited answers over a finite research library — plus a complete 6-dimension manifest and a standalone runnable `search_kb.py` CLI. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract`, and deliverables in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake, 6-Dim Manifest & Runnable Search CLI (Turns 1–2)

1. Run forensic intake and build the versioned paragraph index + standalone runnable `/app/output/search_kb.py` CLI (neither command touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work --out /app/output build-kb
   ```
   This produces `/app/output/manifest_6dim.json`, `/app/output/manifest_6dim.csv`, `/app/output/kb_index.json`, and the standalone runnable **`/app/output/search_kb.py`** CLI covering all **6 mandatory library dimensions**: (1) file types, (2) metadata, (3) directory hierarchy, (4) byte-identical duplicates, (5) version lineage (`active_latest` vs `superseded`), and (6) POSIX permissions & provenance.
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Inspect source files and administrative version notes efficiently via `toolkit.py read-batch` and query the KB deterministically using:
   ```bash
   python3 /app/output/search_kb.py --index /app/output/kb_index.json --query "<terms>" --top-k 8
   python3 /app/output/search_kb.py --index /app/output/kb_index.json --query "<historical query>" --version v1 --include-superseded
   ```

## 2. Version-Aware Grounded QA & 4-Tier Uncertainty Protocol (See `references/rubric-and-method.md`)

1. **Sentence-Level Verbatim Back-Links**: Every factual assertion in every answer MUST link to a verbatim substring verified in `/app/work/text_cache/` with exact `(file_id, rel_path, version, page, section, paragraph, line_start..line_end)` coordinates (`<file_id>#<version>/p<page>/§<section>/¶<para>/L<start>-L<end>`).
2. **Strict Version, Alias & Recovery Governance**:
   - Read ALL **administrative version notes**, changelogs, and alias tables inside `/input/` before resolving canonical vs superseded documents — never trust filenames alone.
   - Reconcile document aliases (multiple IDs/filenames pointing to the same physical file or work) explicitly in `manifest_6dim.json` and `result.json`.
   - Default to the latest canonical version and disclose excluded superseded versions explicitly; cite a superseded version ONLY when explicitly queried or comparing versions, always labeling it superseded.
   - Execute any requested **library recovery / repair / indexing operations** cleanly under `/app/output/` (never mutating `/input/`) and log every operation in `/app/work/operations.jsonl`.
3. **Strict 4-Tier Uncertainty & Abstention Gating**:
   - `answered_verified`: directly supported by verified verbatim quote(s) from the right version(s).
   - `conflicting_evidence`: two credible sources disagree (incompatible values or opposite polarity) -> quote **BOTH sides verbatim** with locators, assign a `CF###` ID, never silently pick one side.
   - `partial_or_restricted`: relevant file is unreadable, encrypted, scanned without text layer, or permission-restricted -> state exact file and access error, never pretend it was read.
   - `not_in_library`: the supplied snapshot genuinely lacks evidence -> **ZERO fabricated citations**, confidence `0.0`, name the exact missing concepts and the closest files/versions checked.

## 3. Direct Contract Deliverables & Zero-Warning Audit (Mandatory Before Finishing)

1. Author `/app/output/result.json` directly with exact `case_id` and **100% of `output_contract` fields** populated cleanly (plus 6-dim manifest summary, version groups, answers with verbatim locators, conflicts, uncertainty, and sources).
2. Save readable `/app/output/answers.md` and flat `/app/output/evidence.csv` alongside `/app/output/manifest_6dim.json`, `/app/output/kb_index.json`, and `/app/output/search_kb.py`.
3. Run the independent zero-warning auditor (which also runs `search_kb.py --self-check` and verifies every verbatim quote + page + `output_contract` field):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
   ```
   Fix any error or warning and re-run `audit` until `ok: true` and `zero_warnings: true`.
