---
name: topic-novelty-feasibility-auditor
description: Deliver a complete, decision-ready research topic and novelty-feasibility assessment over a finite prior-work corpus: (1) decompose a research idea into falsifiable problem statements with object, variables, baselines, metrics, and falsification conditions; (2) build a multi-dimensional prior-work comparison matrix flagging incomparable benchmarks; (3) audit novelty boundaries by type (method, data, domain transfer, conclusion revision) against verbatim prior-work quotes while registering contrary evidence (global_novelty_claim=false); and (4) perform conditional feasibility and quantitative constraint arithmetic verification (data, compute/equipment, timeline, budget, ethics) separating verified prerequisites from explicit assumptions and ranked risks. Triggers include 科研选题, 创新性评估, 新颖性, 可行性判断, 已有工作比较, 问题定义, 冲突证据, 选题立项, topic evaluation, novelty audit, feasibility assessment, prior work matrix.
---

# Research Topic Definition, Novelty Boundary & Conditional Feasibility Auditor

An agent-assisted, forensic-grounded Skill that delivers ALL **four tightly coupled decision deliverables** required before grant submission, study registration, or manuscript positioning:
1. **Falsifiable Problem Definition** (`problem_definition`)
2. **Multi-Dimensional Prior-Work Comparison Matrix** (`prior_work_matrix`)
3. **Typed Novelty Boundary Audit + Contrary Evidence Registry** (`novelty_assessment`)
4. **Conditional Feasibility & Quantitative Constraint Audit** (`feasibility_assessment`)

## Core Execution Workflow (Follow in Exact Order)

```bash
SKILL_DIR=/skills/weekly-skill
```

### Step 1: One-Shot Forensic Intake & Full-Text Inspection

```bash
python3 "$SKILL_DIR/scripts/intake.py" \
  --input /input --work /app/work --out /app/output \
  --challenge-id challenge-041f89c5 intake

python3 "$SKILL_DIR/scripts/intake.py" --work /app/work dump --max-chars 5000
```

Read `/app/work/briefing.md`, `/input/case.json`, and `/input/task.md` (if present). Inspect EVERY supplied prior-work paper, proposal note, and constraint specification using `intake.py read` / `find`.

### Step 2: Write Complete 4-Pillar Evaluation Plan (`/app/work/eval_plan.json`)

Write `/app/work/eval_plan.json`:

```json
{
  "case_id": "<exact case_id from /input/case.json>",
  "live_search": false,
  "global_novelty_claim": false,
  "problem_definition": {
    "raw_idea": "...",
    "research_object": "...",
    "key_variables": {"independent": [], "dependent": [], "confounders": []},
    "baselines_and_comparators": ["..."],
    "primary_outcomes_and_units": ["..."],
    "falsifiable_hypotheses": [
      {"hypothesis_id": "H1", "statement": "...", "success_threshold": "...", "falsification_condition": "..."}
    ]
  },
  "retrieval_coverage": {
    "prior_works_count": 9,
    "live_search_executed": false,
    "scope_bounds": "All novelty judgments are strictly relative to the supplied finite corpus (global_novelty_claim=false).",
    "prospective_prior_art_protocol": {
      "databases": ["PubMed", "Web of Science", "arXiv", "OpenAlex"],
      "boolean_query": "...",
      "exclusion_rules": ["..."]
    }
  },
  "prior_work_matrix": [
    {
      "paper_id": "W01",
      "file_id": "F001",
      "title": "<exact title>",
      "year": 2024,
      "task": "...",
      "object_or_population": "...",
      "method": "...",
      "data_and_scale": "...",
      "evaluation_metric": "...",
      "key_result": "...",
      "comparability": "directly_comparable | partially_comparable | not_comparable",
      "comparability_reason": "Explain why metrics/datasets/populations are or are not directly comparable.",
      "evidence_ids": ["EV001"]
    }
  ],
  "novelty_assessment": {
    "overall_verdict": "novel_in_corpus | incremental | covered_by_prior | unverified_or_unclear",
    "global_novelty_claim": false,
    "claims": [
      {
        "claim_id": "NC1",
        "claim_text": "...",
        "novelty_type": "method_innovation | data_or_benchmark_innovation | domain_transfer | conclusion_revision | integration_engineering",
        "verdict": "novel_in_corpus | incremental | covered_by_prior | unverified_or_unclear",
        "closest_prior_ids": ["W01"],
        "overlap_summary": "Exactly what prior work already achieves",
        "delta_boundary": "Exactly what differs (or why it is already covered)",
        "evidence_ids": ["EV001"],
        "confidence": 0.78,
        "confidence_basis": ["Compared directly against W01 verbatim results"]
      }
    ],
    "contrary_or_negative_evidence": [
      {"conflict_id": "CE1", "paper_id": "W02", "evidence_id": "EV002", "contrary_finding": "...", "impact_on_proposal": "..."}
    ],
    "research_gaps": [
      {"gap_id": "G1", "statement": "...", "tested_scope": "...", "next_evidence_needed": "..."}
    ]
  },
  "feasibility_assessment": {
    "overall_verdict": "feasible_as_scoped | conditionally_feasible | infeasible_under_constraints | insufficient_evidence",
    "prerequisites": [
      {
        "dimension": "data_availability | compute_or_equipment | experimental_conditions | timeline_window | budget_and_resources | team_and_ethics",
        "requirement": "...",
        "status": "verified_from_material | explicit_assumption | constraint_violated | missing_prerequisite",
        "evidence_or_assumption_note": "...",
        "evidence_ids": []
      }
    ],
    "quantitative_constraint_checks": [
      {
        "check_id": "QC1",
        "constraint_name": "budget | timeline | sample_size | compute_hours",
        "required_value": 120,
        "available_limit": 100,
        "unit": "GPU_hours",
        "operator": "<=",
        "note": "Check automatically recomputed by run.py"
      }
    ],
    "failure_risks_and_mitigations": [
      {"risk_id": "RK1", "severity": "high | medium | low", "risk": "...", "mitigation_or_fallback": "..."}
    ]
  },
  "evidence_records": [
    {"evidence_id": "EV001", "paper_id": "W01", "file_id": "F001", "page": 1, "section": "Abstract", "quote": "<EXACT verbatim substring from text_cache>"}
  ],
  "decision_recommendation": {
    "recommendation": "proceed | proceed_with_scope_revision | hold_for_missing_evidence | do_not_proceed_as_scoped",
    "rationale": "Coherent synthesis tying problem definition, novelty boundary, contrary evidence, and feasibility together."
  },
  "contract_overrides": {
    "<any extra top-level key required by output_contract>": "<exact typed value>"
  },
  "uncertainty": []
}
```

**Non-negotiable decision guardrails:**
1. **Never conflate "not found in corpus" with "globally novel"** (`global_novelty_claim: false`, `live_search: false`).
2. **Never disguise domain transfer as method innovation** — classify each claim's true `novelty_type` rigorously.
3. **Never write vague "technically feasible" hand-waving** — every prerequisite must be explicitly tagged `verified_from_material`, `explicit_assumption`, `constraint_violated`, or `missing_prerequisite`, and every quantitative constraint checked deterministically by Python arithmetic!
4. **Always register contrary/negative evidence** when supplied prior works challenge the proposal's assumptions or feasibility.
5. **100% `output_contract` compliance** via `contract_overrides` or mapped fields.

### Step 3: Run Quantitative Constraint Recompute & Independent Audit

```bash
python3 "$SKILL_DIR/scripts/run.py" \
  --input /input --work /app/work --out /app/output \
  --plan /app/work/eval_plan.json

python3 "$SKILL_DIR/scripts/validate.py" \
  --input /input --work /app/work --out /app/output
```

Outputs under `/app/output/`:
- `result.json`, `assessment_report.md`, `prior_work_matrix.csv`, `novelty_claims.csv`, `feasibility_checks.csv`, `evidence.jsonl`, `operations.jsonl`, `audit_report.json`.

Fix any constraint mismatch or unmatched verbatim quote flagged by `validate.py` until `ok: true`.

## Self-Test (Synthetic Fixtures Only)

```bash
python3 -B "$SKILL_DIR/scripts/selftest.py"
```
