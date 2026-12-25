---
name: systematic-review-prisma
description: Execute an auditable, PRISMA 2020-reconciled systematic literature review over a finite multi-source corpus (PDFs, JSON, CSV, Markdown): build executable database-specific Boolean search strategies (separating executed snapshot logs from prospective protocols), freeze versioned clause-level inclusion/exclusion criteria, perform deterministic deduplication and two-stage screening (Title/Abstract then Full-Text PDF) with verbatim locators, reconcile PRISMA equations via toolkit.py check-prisma, extract structured study data and design-appropriate quality/RoB appraisal (RoB 2, ROBINS-I/NOS, AMSTAR-2, experimental rubric), synthesize conflict matrices and bounded gaps, and pass zero-warning forensic audit. Triggers include 系统性文献综述, 检索式, 纳排标准, 筛选记录, 质量评价, 偏倚风险, PRISMA, 证据回链, systematic review, Boolean query, screening log, risk of bias, RoB, PRISMA flow.
---

# Reproducible Systematic Literature Review (PRISMA 2020)

Deliver an independently reproducible systematic review over the supplied finite corpus. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract`, and deliverables specified in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake & Document Inspection (Turns 1–3)

1. Run one-shot forensic intake (hashes, POSIX permissions, byte-duplicates, PDF/DOCX/text `[P###:L####]` line cache, and `output_contract` checklist — never touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Read real source files efficiently in batches (cutting turns dramatically):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work read-batch F001 F002 F003 F004 --max-lines 90
   ```
   Use `toolkit.py read <file_id> --page N` or `toolkit.py find "<phrase>"` for full-text eligibility, methods, bias domains, and exact numeric tables.
4. Create `/app/output/result.json` early with exact `case_id` and every required `output_contract` field, updating atomically.

## 2. Five-Stage Protocol-Governed Review (See `references/rubric-and-method.md`)

1. **Executable Search Strategy (`protocol.md`, `search_strategy.json`)**
   - Decompose the review question via PICO/PECO/SPIDER into executable, database-specific Boolean queries (e.g., PubMed `[tiab]`/`[MeSH]`, Web of Science `TS=`, Scopus `TITLE-ABS-KEY`, OpenAlex) with explicit date/language filters and segment-by-segment rationale.
   - Label every query `executed_on_snapshot` vs `prospective_protocol`. Never claim a live external search ran (`live_search: false`).

2. **Versioned Clause-Level Eligibility Criteria**
   - Freeze explicit inclusion (`I1..In`) and exclusion (`E1..Em`) clauses with clear precedence (`duplicate_check -> exclusion_clauses -> inclusion_clauses`) and tie/conflict escalation rules. Record any protocol amendment explicitly.

3. **Deterministic Deduplication & Two-Stage Screening (`screening.jsonl`, `screening.csv`)**
   - Account for EVERY input record exactly once. Deduplicate by DOI/arXiv/PMID/SHA-256/title+author+year; retain duplicates with `is_duplicate: true`, `duplicate_of`, and `stage1_ta_decision: "duplicate"` (never delete rows).
   - Stage 1 (Title/Abstract): record `stage1_ta_decision` (`include`/`exclude`/`duplicate`/`pending_review`), clause code (`E#` or `I#_not_met`), and verbatim quote + locator.
   - Stage 2 (Full-Text): assess all Stage-1 `include` records against full text; separate `fulltext_not_available` (access gap) from content exclusions. Never claim dual human screening (`dual_human_screening: false`); flag any discrepancies with supplied labels transparently.
   - Reconcile PRISMA 2020 counts deterministically before finalizing:
     ```bash
     python3 /skills/weekly-skill/scripts/toolkit.py check-prisma --screening /app/output/screening.jsonl
     ```

4. **Structured Extraction & Design-Appropriate Quality / RoB Appraisal (`extraction.csv`, `risk_of_bias.csv`)**
   - Extract 1:1 rows for EVERY included study (design, population, intervention, comparator, outcome, sample size, numeric effect & units, direction). Mark absent fields `"not_reported"` — never fabricate or copy across studies.
   - Match the appraisal instrument to study design (see `assets/rob_rubric.json`): **RoB 2** (RCT), **ROBINS-I / NOS** (observational/cohort), **AMSTAR-2** (systematic review), or **Experimental-Validity-Rubric** (bench/computational). Cite a verbatim quote + locator per domain and explicitly state how quality/bias modifies synthesis certainty.

5. **Evidence-Anchored Synthesis, Conflict Matrix, Bounded Proposals & Gaps (`synthesis.md`, `evidence.jsonl`, `claims.jsonl`)**
   - Synthesize honestly via vote-count / structured narrative (no fabricated pooled meta-analysis effect or GRADE certainty unless explicitly computed from compatible data).
   - Present conflicting studies side-by-side across population, method, comparator, outcome/units, and bias level (classify direct contradiction vs heterogeneity).
   - **Adaptive Decision Mode (Case-Driven)**:
     - If the case asks for a **prospective screening/search protocol**, provide executable source-specific Boolean strings, date/language filters, screening & tie-break rules, duplicate rules, and stopping criteria — clearly marked `prospective_protocol` (`live_search: false`).
     - If the case includes a **bounded proposal or quantitative constraint scenario**, link every design choice to prior `evidence_ids`, mark thresholds `proposed`, verify all numeric inequalities/budgets/timelines with Python arithmetic (exact inputs & margins), and never claim planned experiments ran.
   - Distinguish tested-scope research gaps from global absence (`field_wide: false`).

## 3. Zero-Warning Independent Forensic Audit (Mandatory Before Finishing)

```bash
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
```

Do NOT finish until `audit_report.json` reports `ok: true`, `0 errors`, and `0 warnings` (every `output_contract` key present, every verbatim quote & page verified in `/app/work/text_cache/`, PRISMA counts reconciled, and `operations.jsonl` copied into `/app/output/`).
