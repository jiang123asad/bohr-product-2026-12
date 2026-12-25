---
name: topic-novelty-feasibility-auditor
description: "Deliver a complete, decision-ready research topic, novelty-boundary, and conditional feasibility assessment over a finite prior-work corpus (PDFs, Markdown, JSON, CSV). Decompose research ideas into falsifiable hypotheses, build a comparability-aware prior-work matrix, classify novelty claims by type against verbatim prior-work quotes while registering contrary evidence (global_novelty_claim=false), verify quantitative feasibility/resource inequalities via toolkit.py check-constraints, include prospective prior-art protocols, and pass zero-warning forensic auditing. Triggers include 科研选题, 创新性评估, 新颖性, 可行性判断, 已有工作比较, 问题定义, 冲突证据, 选题立项, topic evaluation, novelty audit, feasibility assessment, prior work matrix."
---

# Research Topic Definition, Novelty Boundary & Conditional Feasibility Auditor

Deliver a rigorous, evidence-linked go/revise/hold decision covering ALL **four tightly coupled pillars** (falsifiable problem definition, comparability-aware prior-work matrix, typed novelty boundary with contrary evidence, and conditional feasibility with quantitative constraint verification). Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract` schema, and deliverables in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake & Overview (Turns 1–3)

1. Run one-shot forensic intake and compact full-corpus overview (never touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work summary-all --lines 20
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Inspect all prior works, proposal specs, and constraint sheets efficiently via `toolkit.py read-batch F001 F002 F003 F004 --max-lines 90` and `toolkit.py find` / `read`.
4. Create `/app/output/result.json` early with exact `case_id` and every `output_contract` field, updating atomically.

## 2. Four-Pillar Assessment Protocol (See `references/rubric-and-method.md` & `assets/feasibility_checklist.json`)

1. **Falsifiable Problem Definition (`problem_definition`)**
   - Convert vague research ideas into concrete testable statements specifying: research object, independent/dependent/confounding variables, baselines/comparators, primary outcomes & units, quantitative success thresholds, and explicit **falsification conditions**.

2. **Comparability-Aware Prior-Work Comparison Matrix (`prior_work_matrix.csv`)**
   - Account for EVERY supplied record/source (reconciling `total_records` vs `unique_works`). Compare the proposal against every prior work across `task`, `object/population`, `method`, `data & scale`, `evaluation metric`, and `key result` (each backed by a contiguous verbatim quote + exact page/line locator).
   - Tag every pair `directly_comparable`, `partially_comparable`, or `not_comparable`, explaining explicitly why metrics, populations, or datasets preclude direct comparison.

3. **Typed Novelty Boundary, Contrary Evidence & Prospective Protocol (`novelty_claims.csv`, `evidence.jsonl`, `claims.jsonl`)**
   - Classify each claim honestly: `method_innovation`, `data_or_benchmark_innovation`, `domain_transfer`, `conclusion_revision`, or `integration_engineering`. Never disguise domain transfer as method innovation.
   - Assign corpus-scoped verdicts (`novel_in_corpus`, `incremental`, `covered_by_prior`, `unverified_or_unclear`) with `global_novelty_claim: false` and `live_search: false`. Provide an executable **prospective prior-art search & screening protocol** (Boolean queries, databases, filters, stop rules) for external verification.
   - Actively register **contrary / negative / failure evidence** from supplied works that challenges the proposal's assumptions or transferability, quoting both sides verbatim.

4. **Conditional Feasibility & Deterministic Constraint Arithmetic (`feasibility_checks.csv`)**
   - Audit all 6 prerequisite dimensions: `data_availability`, `compute_or_equipment`, `experimental_conditions`, `timeline_window`, `budget_and_resources`, `team_and_ethics`.
   - Label EVERY prerequisite explicitly as `verified_from_material`, `explicit_assumption`, `constraint_violated`, or `missing_prerequisite` — never write generic "technically feasible".
   - Verify EVERY quantitative budget/compute/time/sample inequality deterministically via Python:
     ```bash
     python3 /skills/weekly-skill/scripts/toolkit.py check-constraints --spec /app/work/constraints.json
     ```
   - Deliver a coherent conditional verdict (`feasible_as_scoped`, `conditionally_feasible`, `infeasible_under_constraints`, `insufficient_evidence`), ranked failure risks with concrete mitigations/fallbacks, and a unified decision recommendation (never claiming planned experiments were completed).

## 3. Seven-Point Pre-Flight & Zero-Warning Audit (Mandatory Before Finishing)

Verify: (1) exact `case_id` & 100% `output_contract` fields; (2) all prior works reconciled; (3) contiguous verbatim quotes with exact `(file_id, page, line_start..line_end)`; (4) contrary evidence explicitly registered; (5) Python-verified constraint arithmetic; (6) `live_search: false`, `global_novelty_claim: false`, `field_wide: false`; (7) companion deliverables (`assessment_report.md`, `prior_work_matrix.csv`, `novelty_claims.csv`, `feasibility_checks.csv`, `evidence.jsonl`, `claims.jsonl`) saved in `/app/output/`.

```bash
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
```

Fix any error or warning and re-run `audit` until `ok: true` and `zero_warnings: true`.
