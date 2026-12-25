---
name: topic-novelty-feasibility-auditor
description: Deliver a complete, decision-ready research topic, novelty-boundary, and conditional feasibility assessment over a finite prior-work corpus (PDFs, Markdown, JSON, CSV): (1) decompose a research idea into falsifiable hypotheses with object, variables, baselines, metrics, and falsification criteria; (2) build a multi-dimensional prior-work comparison matrix flagging incomparable benchmarks; (3) classify novelty claims by type (method, data, domain transfer, conclusion revision) against verbatim prior-work quotes while registering contrary evidence (global_novelty_claim=false); and (4) audit conditional feasibility and verify quantitative resource/budget/time/sample inequalities via toolkit.py check-constraints, passing zero-warning forensic audit. Triggers include 科研选题, 创新性评估, 新颖性, 可行性判断, 已有工作比较, 问题定义, 冲突证据, 选题立项, topic evaluation, novelty audit, feasibility assessment, prior work matrix.
---

# Research Topic Definition, Novelty Boundary & Conditional Feasibility Auditor

Deliver a rigorous, evidence-linked go/revise/hold decision covering ALL **four tightly coupled pillars** (problem definition, prior-work comparison, novelty boundary, and conditional feasibility). Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract`, and deliverables in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake & Document Inspection (Turns 1–3)

1. Run one-shot forensic intake (never touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Inspect all supplied prior works and proposal/constraint files efficiently in batches:
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work read-batch F001 F002 F003 F004 --max-lines 90
   ```
   Use `toolkit.py read` / `find` for exact benchmarks, sample sizes, budgets, equipment limits, and negative findings.
4. Create `/app/output/result.json` early with exact `case_id` and every required `output_contract` key, updating atomically.

## 2. Four-Pillar Assessment Protocol (See `references/rubric-and-method.md`)

1. **Falsifiable Problem Definition**
   - Transform vague research ideas into concrete, testable statements specifying: research object, independent/dependent/confounding variables, baselines/comparators, primary outcomes & units, quantitative success thresholds, and explicit **falsification conditions**.

2. **Multi-Dimensional Prior-Work Comparison Matrix (`prior_work_matrix.csv`)**
   - Compare the proposal against EVERY supplied prior work across: `task`, `object/population`, `method`, `data & scale`, `evaluation metric`, and `key result` (each backed by verbatim quote + page/line locator).
   - Tag every pair as `directly_comparable`, `partially_comparable`, or `not_comparable`, explicitly stating why metrics, datasets, or populations prevent direct comparison.

3. **Typed Novelty Boundary & Contrary Evidence Registry (`novelty_claims.csv`, `evidence.jsonl`, `claims.jsonl`)**
   - Classify each proposed contribution honestly using `assets/novelty_rubric.json`: `method_innovation`, `data_or_benchmark_innovation`, `domain_transfer`, `conclusion_revision`, or `integration_engineering`. Never disguise domain transfer as method innovation.
   - Assign a corpus-scoped verdict (`novel_in_corpus`, `incremental`, `covered_by_prior`, `unverified_or_unclear`) with `global_novelty_claim: false` and `live_search: false` — never equate "not in corpus" with "nobody has studied this". Include a prospective prior-art search protocol.
   - Explicitly register **contrary / negative / failure evidence** from supplied works that challenges the proposal's core assumptions, explaining its decision impact.

4. **Conditional Feasibility & Deterministic Constraint Verification (`feasibility_checks.csv`)**
   - Audit all 6 prerequisite dimensions (`assets/feasibility_checklist.json`): `data_availability`, `compute_or_equipment`, `experimental_conditions`, `timeline_window`, `budget_and_resources`, `team_and_ethics`.
   - Label EVERY prerequisite explicitly as `verified_from_material`, `explicit_assumption`, `constraint_violated`, or `missing_prerequisite` — never write hand-waving "technically feasible".
   - Put all quantitative resource/budget/time/sample inequalities into `/app/work/constraints.json` and verify arithmetic deterministically:
     ```bash
     python3 /skills/weekly-skill/scripts/toolkit.py check-constraints --spec /app/work/constraints.json
     ```
   - Deliver a coherent conditional verdict (`feasible_as_scoped`, `conditionally_feasible`, `infeasible_under_constraints`, `insufficient_evidence`), ranked failure risks with concrete mitigations/fallbacks, and a unified go/revise/hold recommendation.
   - **Adaptive Multi-Mode Coverage**: Account for every supplied record/source (reconciling total records vs unique works), include an executable **prospective screening/search protocol** (Boolean strings, filters, inclusion/exclusion, stopping criteria; `live_search: false`), and never claim planned experiments ran or global novelty was established.

## 3. Zero-Warning Independent Forensic Audit (Mandatory Before Finishing)

```bash
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
```

Confirm `audit_report.json` reports `ok: true`, `0 errors`, and `0 warnings` (100% `output_contract` compliance, 100% verbatim quote grounding, zero global-novelty overclaiming, `operations.jsonl` present in `/app/output/`).
