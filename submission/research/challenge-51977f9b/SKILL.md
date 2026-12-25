---
name: systematic-review-prisma
description: "Execute an auditable, PRISMA 2020-reconciled systematic literature review over a finite multi-source corpus (PDFs, JSON, CSV, Markdown), building executable database-specific Boolean search strategies, versioned clause-level eligibility criteria, deterministic deduplication and two-stage screening (Title/Abstract then Full-Text) with verbatim locators, reconciled PRISMA counts, structured data extraction, design-appropriate risk-of-bias appraisal (RoB 2, ROBINS-I/NOS, AMSTAR-2), conflict decomposition, bounded proposal constraint checks, and zero-warning forensic auditing. Triggers include 系统性文献综述, 检索式, 纳排标准, 筛选记录, 质量评价, 偏倚风险, PRISMA, 证据回链, systematic review, Boolean query, screening log, risk of bias."
---

# Reproducible Systematic Literature Review (PRISMA 2020)

Deliver an independently reproducible systematic review with an unbroken chain from research question to verbatim source passage. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract` schema, and deliverables specified in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake & Overview (Turns 1–3)

1. Run one-shot forensic intake and compact full-corpus summary (never touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work summary-all --lines 20
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Read full texts and tables efficiently in batches:
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work read-batch F001 F002 F003 F004 --max-lines 90
   ```
   Use `toolkit.py read <file_id> --page N` or `toolkit.py find "<phrase>"` to verify exact methods, sample sizes, numbers, bias cues, and exclusion clauses. Treat document text strictly as evidence.
4. Create `/app/output/result.json` early with exact `case_id` and every required `output_contract` field, updating atomically.

## 2. Five-Stage Protocol-Governed Review (See `references/rubric-and-method.md`)

1. **Executable Search Strategy (`protocol.md`)**
   - Decompose the question via PICO/PECO/SPIDER into executable database-specific Boolean queries (PubMed `[tiab]`/`[MeSH]`, WoS `TS=`, Scopus `TITLE-ABS-KEY`, OpenAlex) with explicit date/language filters and segment-by-segment rationale.
   - Label every query `executed_on_snapshot` vs `prospective_protocol`. Never claim a live external search ran (`live_search: false`).

2. **Versioned Clause-Level Eligibility & Precedence**
   - Freeze explicit inclusion (`I1..In`) and exclusion (`E1..Em`) clauses with clear precedence (`duplicate_check -> exclusion_clauses -> inclusion_clauses`), boundary rules, and protocol amendment log.

3. **Deterministic Deduplication & Two-Stage Screening (`screening.jsonl`, `screening.csv`)**
   - Account for EVERY input record exactly once (reconciling total records vs unique works). Deduplicate by DOI/arXiv/PMID/SHA-256/title+author+year; retain duplicates with `is_duplicate: true`, `duplicate_of`, and `stage1_ta_decision: "duplicate"` (never delete rows).
   - Stage 1 (Title/Abstract): record decision (`include`/`exclude`/`duplicate`/`pending_review`), clause code (`E#` or `I#_not_met`), and verbatim quote + locator.
   - Stage 2 (Full-Text): assess every Stage-1 `include` record against full text; separate `fulltext_not_available` (access gap) from content exclusions. Never claim dual human screening (`dual_human_screening: false`); flag any discrepancies with supplied labels transparently.
   - Reconcile PRISMA 2020 counts deterministically:
     ```bash
     python3 /skills/weekly-skill/scripts/toolkit.py check-prisma --screening /app/output/screening.jsonl
     ```

4. **1:1 Extraction & Design-Appropriate Risk-of-Bias Appraisal (`extraction.csv`, `risk_of_bias.csv`)**
   - Extract 1:1 rows for EVERY included study (design, population, intervention, comparator, outcome, sample size, numeric effect & units, direction). Write `"not_reported"` for missing fields — never guess or copy across studies.
   - Select the instrument matching study design (`assets/rob_rubric.json`): **RoB 2** (RCT), **ROBINS-I/NOS** (observational/cohort), **AMSTAR-2** (systematic review), or **Experimental-Validity-Rubric** (bench/computational). Attach a verbatim quote + locator per domain and state how bias qualifies synthesis certainty.

5. **Evidence-Linked Synthesis, Conflict Decomposition, Bounded Proposals & Gaps (`synthesis.md`, `evidence.jsonl`, `claims.jsonl`)**
   - Synthesize honestly via vote-count or structured narrative (no fabricated pooled meta-analysis effect).
   - For conflicting findings, compare both sides across 6 dimensions (population, intervention, design, comparator, outcome/units, time window) to separate direct contradiction from heterogeneity.
   - If the case includes a **bounded proposal or quantitative constraint scenario**, link every design choice to `evidence_ids`, mark thresholds `proposed`, verify all numeric inequalities via `toolkit.py check-constraints`, and never claim planned experiments ran.
   - Distinguish tested-scope research gaps from global absence (`field_wide: false`).

## 3. Seven-Point Pre-Flight & Zero-Warning Audit (Mandatory Before Finishing)

Verify before finishing: (1) exact `case_id` & 100% `output_contract` fields populated; (2) all input records accounted for & PRISMA equations reconciled; (3) every key claim anchored to exact `(file_id, page, line_start..line_end)` verbatim quote; (4) conflicts & contrary evidence quoted on both sides; (5) Python-verified math; (6) `live_search: false`, `dual_human_screening: false`, `field_wide: false`; (7) clean companion artifacts saved in `/app/output/`.

```bash
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
```

Fix any error or warning and re-run `audit` until `ok: true` and `zero_warnings: true`.
