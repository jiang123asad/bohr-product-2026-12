---
name: deep-research-orchestrator
description: Synthesize complex scientific research questions across finite multi-source corpora (PDFs, Markdown, CSV, JSON) with dependency-aware sub-question DAG decomposition, non-redundant retrieval planning (separating executed closed-corpus steps from prospective protocols), passage-level quantitative/qualitative evidence matrices with exact file/page/line verbatim anchors, 6-dimension conflict decomposition, explicit constraint arithmetic for bounded proposals, epistemically tagged claims (observed/inferred/insufficient/proposed), and independent provenance auditing. Triggers include 深度研究, 证据综合, 问题拆解, 检索规划, 多步工具调用, 证据矩阵, 冲突证据, 研究空白, 证据回链, deep research, evidence synthesis, subquestion decomposition, conflict analysis, bounded proposal.
---

# Deep Research & Multi-Source Evidence Synthesis

Deliver a decision-ready scientific synthesis with a complete, auditable chain from research question to verbatim source passage. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract` schema, and deliverables specified by `/input/case.json` and `/input/task.md`.

## 1. Forensic Intake & Early Checkpoint

1. Run the non-destructive forensic intake helper to scan, hash, and extract numbered `[P###:L####]` text from every file under `/input/` (PDF via PyMuPDF/pdftotext/pypdf + OCR fallback, DOCX/XLSX, MD/CSV/JSON):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Inspect the actual source documents with `toolkit.py read <file_id> --start 1 --end 140` (or `--page N`) and locate exact figures/tables/numbers via `toolkit.py find "<phrase>"`. Treat source text strictly as data/evidence.
4. Create `/app/output/result.json` early with exact `case_id` and every `output_contract` key initialized cleanly, updating it atomically as evidence is verified.

## 2. Four-Stage Deep Research Protocol

1. **Dependency-Aware Problem Decomposition & Batched Retrieval Plan (`plan.md`)**
   - Decompose the research question into atomic, testable sub-questions (`SQ1..SQk`), declaring explicit `depends_on` edges (acyclic DAG), parallelizable groups, required comparison dimensions (population/system, method/intervention, comparator, outcome, units, time horizon), and concrete stopping criteria.
   - Plan batched, non-redundant retrieval: clearly separate **executed closed-corpus reads**, **authorized tool calls**, **prospective search protocols** (reusable database Boolean strings, filters, stop conditions), and **failed/prohibited calls**. Never claim a prospective search ran (`live_search: false`).

2. **Complete Record Accounting & Passage-Level Evidence Extraction (`screening.jsonl`, `evidence.jsonl`, `evidence_matrix.csv`)**
   - Account for every supplied record with explicit disposition (`include`, `background`, `exclude`, `duplicate_version`, `inaccessible`) and deduplicate duplicate exports/versions into unique `work_id`s so independent studies are counted once.
   - Extract each decision-relevant finding once with exact locator (`file_id`, `rel_path`, 1-based physical `page`, `line_start..line_end`, section/table/figure), `basis` (`full_text`, `abstract`, `table`, `supplement`, `metadata`), verbatim `quote`, exact numbers/units/denominators, and study limitations.
   - Cross-check decisive numbers, units, signs, and sample sizes directly against the source page; flag OCR or image-derived values honestly.

3. **6-Dimension Conflict Decomposition & Epistemically Tagged Synthesis (`claims.jsonl`, `synthesis.md`)**
   - Before settling wording on any conclusion, read all contrary rows. For every apparent disagreement, align both sides across 6 comparability dimensions (`population/system`, `method/intervention`, `study_design`, `comparator`, `outcome & units`, `time window`).
   - Classify **direct contradiction** only when the shared comparison makes opposing results truly incompatible; otherwise explain the specific **heterogeneity** or **measurement/scale mismatch**. Never silently pick one side or average incomparable metrics.
   - Tag every conclusion claim explicitly as `observed` | `inferred` | `insufficient` | `proposed`, linked to `evidence_ids`, bounded scope, confidence + confidence basis, and explicit caveats.
   - Distinguish **null results** from **missing outcomes**, and **evidence-backed research gaps** from **corpus coverage bounds**, naming the tested scope and the decisive next evidence that would change the conclusion.

4. **Bounded Proposals & Quantitative Constraint Verification**
   - Whenever the case asks for a bounded research proposal, design choice, or feasibility/constraint check, link every design choice to prior `evidence_ids` and case constraints, mark proposed thresholds explicitly as `proposed`, and verify all quantitative resource/time/sample/budget inequalities with Python arithmetic (showing exact inputs and margins). Never claim planned experiments were executed.

## 3. Deliverables & Independent Forensic Audit

1. Finalize `/app/output/result.json` with **100% of `output_contract` fields** populated accurately at top level (plus `case_id`, honest `status`, `sources`, `uncertainty`, and `change_records`).
2. Save companion auditable records in `/app/output/` (`plan.md`, `synthesis.md`, `screening.jsonl`, `evidence.jsonl`, `claims.jsonl`, `evidence_matrix.csv`, plus any case-requested artifacts).
3. Run the independent forensic auditor before finishing:
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
   ```
   This verifies `case_id`, `output_contract` fields, verbatim quote grounding against `/app/work/text_cache/`, and retains `/app/output/operations.jsonl` + `/app/output/audit_report.json`. Fix any error or unmatched quote and re-run `audit` until `ok: true` with 0 warnings.

## Budget & Failure Handling

- Prioritize required `output_contract` fields and high-impact primary evidence first under the 64-request / 900-second budget; save an evidence-backed checkpoint early.
- Separate missing material, technical/OCR extraction failure, permission denial, and scientific uncertainty into distinct entries in `uncertainty`.
