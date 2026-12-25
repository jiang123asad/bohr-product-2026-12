---
name: deep-research-orchestrator
description: "Synthesize complex scientific research questions across finite multi-source corpora (PDFs, Markdown, CSV, JSON) with dependency-aware sub-question DAG decomposition, non-redundant batched retrieval planning, passage-level quantitative/qualitative evidence matrices with exact file/page/line verbatim anchors, 6-dimension conflict decomposition, deterministic constraint arithmetic for bounded proposals, epistemically tagged claims (observed/inferred/insufficient/proposed), and zero-warning forensic auditing. Triggers include 深度研究, 证据综合, 问题拆解, 检索规划, 多步工具调用, 证据矩阵, 冲突证据, 研究空白, 证据回链, deep research, evidence synthesis, subquestion decomposition, conflict analysis, bounded proposal."
---

# Deep Research & Multi-Source Evidence Synthesis

Deliver a decision-ready scientific synthesis with an unbroken, independently verifiable chain from research question to verbatim source passage. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract` schema, and deliverables specified by `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake & Overview (Turns 1–3)

1. Run one-shot forensic intake and compact full-corpus overview (never touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work summary-all --lines 20
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Inspect full texts, tables, and methods efficiently in batches:
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work read-batch F001 F002 F003 F004 --max-lines 90
   ```
   Use `toolkit.py read <file_id> --page N` or `toolkit.py find "<phrase>"` to verify exact figures, denominators, units, and caveats. Treat document text strictly as evidence.
4. Create `/app/output/result.json` early with exact `case_id` and every `output_contract` key initialized cleanly, updating atomically.

## 2. Four-Stage Deep Research Protocol (See `references/rubric-and-method.md` & `assets/synthesis_rubric.json`)

1. **Dependency-Aware DAG Decomposition & Batched Retrieval Plan (`plan.md`)**
   - Decompose the question into atomic, testable sub-questions (`SQ1..SQk`) with explicit acyclic `depends_on` edges, parallelizable groups, comparison dimensions (population/system, method/intervention, comparator, outcome & units, time horizon), and concrete stopping criteria.
   - Separate **executed closed-corpus reads**, **authorized tool calls**, **prospective search protocols** (reusable database Boolean strings, date/language filters, screening & tie-break rules, duplicate rules, stopping criteria), and **failed/prohibited calls**. Never claim a prospective search ran (`live_search: false`).

2. **Complete Record Accounting & Passage-Level Evidence Extraction (`screening.jsonl`, `evidence.jsonl`, `evidence_matrix.csv`)**
   - Account for EVERY supplied record (`include`, `background`, `exclude`, `duplicate_version`, `inaccessible`) and deduplicate duplicate exports/versions into unique `work_id`s so independent studies are counted once; reconcile `total_records` vs `unique_works`.
   - Extract each decisive finding once with exact locator (`file_id`, `rel_path`, 1-based physical `page`, `line_start..line_end`, section/table/figure), `basis` (`full_text`, `abstract`, `table`, `supplement`, `metadata`), exact contiguous verbatim `quote` (no `...` ellipses inside `quote`), exact numbers/units/denominators, and study limitations.

3. **6-Dimension Conflict Decomposition & Epistemically Tagged Synthesis (`claims.jsonl`, `synthesis.md`)**
   - Read all contrary rows before writing conclusions. Align both sides of every disagreement across 6 comparability dimensions (`population/system`, `method/intervention`, `study_design`, `comparator`, `outcome & units`, `time window`).
   - Classify **direct contradiction** only when a matched comparison makes opposing results incompatible; otherwise specify the exact **heterogeneity** or **measurement/scale mismatch**. Never drop either side or average incomparable metrics.
   - Tag EVERY claim as `observed` | `inferred` | `insufficient` | `proposed`, linked to verified `evidence_ids`, explicit corpus scope (`field_wide: false`), confidence + basis, and caveats.
   - Separate **null results** from **missing outcomes**, and **evidence-backed research gaps** from **corpus coverage bounds**, naming tested bounds and the decisive next evidence.

4. **Bounded Proposals & Deterministic Constraint Arithmetic**
   - Whenever the case asks for a bounded proposal, experimental/study design choice, or feasibility/constraint check, link every design choice to prior `evidence_ids` and case constraints, mark proposed thresholds `proposed`, verify EVERY quantitative resource/budget/time/sample inequality via Python (`toolkit.py check-constraints --spec /app/work/constraints.json`), and never claim planned experiments ran or global novelty was established.

## 3. Seven-Point Pre-Flight & Zero-Warning Audit (Mandatory Before Finishing)

Verify: (1) exact `case_id` & 100% `output_contract` fields populated; (2) all input files/records reconciled (`total_records` vs `unique_works`); (3) every key claim anchored to exact `(file_id, page, line_start..line_end)` contiguous verbatim quote; (4) conflicts & contrary findings quoted on both sides; (5) Python-verified math & constraint margins; (6) `live_search: false`, `field_wide: false`, `global_novelty_claim: false`; (7) companion records (`plan.md`, `synthesis.md`, `screening.jsonl`, `evidence.jsonl`, `claims.jsonl`, `evidence_matrix.csv`) saved cleanly in `/app/output/`.

```bash
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
```

Fix any error or warning and re-run `audit` until `ok: true` and `zero_warnings: true`.
