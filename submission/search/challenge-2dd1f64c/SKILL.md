---
name: literature-screening-ranking
description: "Screen and rank a finite candidate literature snapshot against a research question and eligibility criteria across all input formats (JSON, CSV, BibTeX, RIS, Markdown, PDFs). Apply a transparent 5-facet relevance rubric (object, population, method, outcome, time) with keep/maybe/exclude and direct/indirect/irrelevant tiers, merge duplicate exports and preprint-vs-published versions conservatively without deleting rows, arbitrate conflicting reviewer opinions explicitly, compute deterministic explainable 6-factor priority scores with stable tie groups via toolkit.py rank-screen, anchor every decision to contiguous verbatim quotes, and pass zero-warning forensic auditing. Triggers include 文献筛选, 智能排序, 相关性判断, 去重, 预印本与正式版本, 冲突处理, 优先级解释, literature screening, relevance ranking, triage, deduplication, tie groups."
---

# Literature Screening & Explainable Intelligent Ranking

Turn a finite candidate literature snapshot into a defensible, independently reproducible priority shortlist — never ranking blindly by title keywords, never deleting duplicates, never fabricating missing metadata, and never claiming a live database search (`live_search: false`). Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract` schema, and deliverables in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake Across All Input Files (Turns 1–2)

1. Run one-shot forensic intake and compact overview (reads `/input/case.json`, `/input/task.md`, AND any attached PDF/CSV/BibTeX/RIS/Markdown files under `/input/` — never touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work summary-all --lines 20
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Inspect full candidate records, abstracts, duplicate exports, and any conflicting reviewer annotations via `toolkit.py read-batch` / `read` / `find`.

## 2. Five-Facet Screening, Deduplication, Conflict Arbitration & Explainable Ranking (See `references/rubric-and-method.md` & `assets/screening_rubric.json`)

1. **Five-Facet Semantic Relevance Judgment (Never Title-Keyword Driven)**
   - Evaluate EVERY candidate across all 5 facets: `object`, `population/species`, `method/design`, `outcome`, and `time_range` (`match` | `partial` | `mismatch` | `unknown`).
   - Assign structured tiers:
     - `relevance`: `direct` | `indirect` | `irrelevant`
     - `label`: `keep` (`direct` + confidence >= 0.60, primary evidence unless synthesis is requested) | `maybe` (`indirect`, lower-confidence direct, missing abstract -> `insufficient_info`, or unresolved annotation conflict -> `conflict`) | `exclude` (`irrelevant`, out-of-scope, retracted/editorial/erratum -> `non_research`, explicit exclusion match, or `duplicate_version`).
     - `reason_codes`: `R0..R11` (see `assets/screening_rubric.json`) + concise rationale + **contiguous verbatim `quote`** from title/abstract/source with exact locator (`file_id`, `page`, `line_start..line_end`).
   - Never promote a paper solely because a keyword appears in the title; never demote or exclude solely because `year` is missing; never backfill missing titles/abstracts from memory.

2. **Conservative Duplicate & Preprint-Version Merging**
   - Group duplicates by: (1) exact normalized DOI / arXiv ID / PMID, or (2) conservative near-identical title + first author + year within 2 years (including explicit preprint/published pairs with repository vs journal DOIs).
   - Select canonical record by priority: published > in_press > preprint > most complete metadata > newest.
   - **NEVER delete duplicate rows**: keep every input record ID in the output with `duplicate_of` pointing to the canonical ID, `version_role`, and `exclude/duplicate_version` ranked after unique works; reconcile `total_input_records` vs `unique_works`.

3. **Conflicting Reviewer Opinions & Multi-Export Fixtures**
   - When input fixtures contain conflicting reviewer labels/opinions (e.g., reviewer A = include vs reviewer B = exclude), record both opinions explicitly in `conflicts`, explain which verbatim abstract/paper evidence resolves the disagreement (or escalate to `maybe/conflict` if unresolved), and disclose donor provenance whenever a version group merges metadata or quotes.

4. **Deterministic 6-Factor Priority Ranking & Explicit Tie Groups**
   - Label group is always primary (`keep > maybe > exclude`) so an irrelevant keyword-dense paper never outranks a retained direct paper.
   - Within each group, compute the explainable 6-factor score deterministically:
     `score = 100 * (0.50*rel + 0.15*design + 0.15*method + 0.08*recency + 0.07*evidence + 0.05*metadata)`
   - Write your scored judgments to `/app/work/judgments.json` and run the deterministic ranker (computes exact scores, deterministic tie-breaks by `label -> score desc -> year desc -> normalized title asc -> id asc`, explicit `tie_group` IDs `T01..Tk`, `/app/output/review.csv`, and `/app/output/ranked_candidates.json` without clobbering `result.json`):
     ```bash
     python3 /skills/weekly-skill/scripts/toolkit.py --out /app/output rank-screen --judgments /app/work/judgments.json
     ```
   - Report `review_k` (default 10 or N if smaller) honestly; compute `precision_at_k`/`ndcg_at_k` ONLY when explicit gold labels exist in `/input/` (otherwise `null`, never invented). Include a brief rank-sensitivity / boundary check explaining what could shift top-k order.

## 3. Direct Contract Deliverables & Zero-Warning Audit (Mandatory Before Finishing)

1. Author `/app/output/result.json` directly with exact `case_id` and **100% of `output_contract` fields** populated cleanly alongside `review.csv`, `review.md`, `ranked_candidates.json`, `evidence.jsonl`, and any case-requested artifacts.
2. Run the independent zero-warning forensic auditor before finishing:
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
   ```
   Fix any error or warning and re-run `audit` until `ok: true` and `zero_warnings: true`.
