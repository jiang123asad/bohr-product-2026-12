---
name: deep-research-orchestrator
description: Orchestrate multi-step deep research and literature evidence synthesis over finite multi-source corpora: build dependency-aware sub-question DAGs, design batched non-redundant retrieval plans (clearly separating executed closed-corpus steps from prospective protocols), extract passage-level quantitative/qualitative evidence matrices with exact file/page/line verbatim anchors, decompose conflicting findings across 6 comparability dimensions (direct contradiction vs population/method/scale heterogeneity), verify bounded proposal/constraint arithmetic, tag every claim epistemically (observed | inferred | insufficient | proposed), and run independent provenance auditing. Triggers include 深度研究, 证据综合, 问题拆解, 检索规划, 多步工具调用, 证据矩阵, 冲突证据, 研究空白, 证据回链, deep research, evidence synthesis, subquestion DAG, conflict matrix, bounded proposal.
---

# Deep Research & Multi-Source Evidence Synthesis Orchestrator

An agent-assisted, end-to-end deep research Skill built for Harbor's multi-source scientific cases. It gives the Agent a **one-shot forensic intake & text-cache layer** (`intake.py`), a **DAG sub-question + batched retrieval planning protocol**, a **passage-level evidence & 6-dimension conflict decomposition engine** (`run.py`), **explicit quantitative constraint verification** for bounded proposals, and an **independent verbatim-anchor auditor** (`validate.py`).

## Core Execution Workflow (Follow in Exact Order)

```bash
SKILL_DIR=/skills/weekly-skill
```

### Step 1: One-Shot Forensic Intake & Document Inspection

```bash
python3 "$SKILL_DIR/scripts/intake.py" \
  --input /input --work /app/work --out /app/output \
  --challenge-id agent-f8fb8bda intake

python3 "$SKILL_DIR/scripts/intake.py" --work /app/work dump --max-chars 5000
```

Read `/app/work/briefing.md`, `/input/case.json`, and `/input/task.md` (if present). Use `intake.py read <file_id> --start N --end M` and `intake.py find "<phrase>"` to verify exact numeric values, sample sizes, units, populations, comparators, study designs, tables, and caveats directly from the real source files.

### Step 2: Write Structured Synthesis Plan (`/app/work/synthesis_plan.json`)

Write `/app/work/synthesis_plan.json` covering ALL 6 mandatory elements (`problem_decomposition`, `retrieval_plan_and_coverage`, `evidence_matrix`, `conflicts`, `claims`, `research_gaps`) plus optional `bounded_proposal_checks`:

```json
{
  "case_id": "<exact case_id from /input/case.json>",
  "research_question": "<exact question>",
  "sub_questions": [
    {
      "sub_question_id": "SQ1",
      "question": "<atomic testable sub-question>",
      "depends_on": [],
      "parallel_group": 1,
      "target_evidence": "primary quantitative effect & comparator",
      "stopping_condition": "All supplied primary sources screened and extracted"
    }
  ],
  "retrieval_plan": {
    "live_search_executed": false,
    "corpus_records_total": 10,
    "unique_works_total": 9,
    "batches": [
      {"batch_id": "B1", "sub_question_ids": ["SQ1", "SQ2"], "mode": "executed_closed_corpus | prospective_protocol | prohibited_or_failed", "query_or_scope": "...", "status": "completed | planned | failed", "yield_count": 9}
    ],
    "screening_summary": [
      {"record_id": "R01", "file_id": "F001", "work_id": "W01", "decision": "include | exclude | background | duplicate_version | inaccessible", "reason": "..."}
    ]
  },
  "evidence_matrix": [
    {
      "evidence_id": "EV001",
      "sub_question_ids": ["SQ1"],
      "record_id": "R01",
      "work_id": "W01",
      "file_id": "F001",
      "page": 2,
      "line_start": 18,
      "line_end": 22,
      "section_or_table": "Results / Table 1",
      "basis": "full_text | abstract | table | supplement | metadata",
      "study_design": "RCT | cohort | experiment | review | modeling | unknown",
      "population_or_system": "...",
      "intervention_or_method": "...",
      "comparator": "...",
      "outcome_and_units": "...",
      "reported_value": "...",
      "direction": "increase | decrease | no_effect | mixed | unclear",
      "time_window": "...",
      "quote": "<EXACT verbatim substring from text_cache>",
      "limitations": "..."
    }
  ],
  "conflicts": [
    {
      "conflict_id": "CF001",
      "sub_question_id": "SQ1",
      "evidence_ids_side_a": ["EV001"],
      "evidence_ids_side_b": ["EV002"],
      "comparability_check": {
        "population_match": "same | different",
        "method_match": "same | different",
        "design_match": "same | different",
        "comparator_match": "same | different",
        "outcome_unit_match": "same | different",
        "time_window_match": "same | different"
      },
      "conflict_type": "direct_contradiction | population_or_method_heterogeneity | scale_or_unit_mismatch",
      "synthesis_explanation": "Explain both sides without silently dropping either or averaging incomparable metrics."
    }
  ],
  "claims": [
    {
      "claim_id": "CL001",
      "sub_question_ids": ["SQ1"],
      "kind": "observed | inferred | insufficient | proposed",
      "statement": "<concise decision-relevant conclusion>",
      "evidence_ids": ["EV001", "EV002"],
      "scope": "Supplied finite corpus (N unique works); field_wide=false",
      "confidence": 0.82,
      "confidence_basis": ["2 independent primary works verified verbatim"],
      "caveats": "..."
    }
  ],
  "research_gaps": [
    {
      "gap_id": "G001",
      "sub_question_id": "SQ3",
      "gap_type": "no_corpus_evidence | unresolved_contradiction | external_validity_gap | constraint_unverified",
      "statement": "...",
      "tested_bounds": "Exact files/queries checked in this snapshot",
      "next_decisive_evidence": "What experiment or study would resolve this gap"
    }
  ],
  "bounded_proposal_checks": [
    {"constraint_name": "...", "inputs": "...", "arithmetic": "...", "status": "satisfied | violated | unverified_assumption"}
  ],
  "contract_overrides": {
    "<any extra top-level key required by output_contract>": "<exact typed value>"
  },
  "uncertainty": []
}
```

**Mandatory Synthesis Guardrails:**
- **DAG Acyclicity**: `sub_questions[].depends_on` must reference valid `sub_question_id`s with zero cycles.
- **No Unanchored Claims**: Every `observed`, `inferred`, or `contradiction` claim MUST link to valid `evidence_id`s whose `quote` appears verbatim in `/app/work/text_cache/`. Only `insufficient` / `proposed` claims may have empty `evidence_ids` if explicitly justified.
- **Count Independent Studies Once**: Deduplicate duplicate records/versions into `work_id` so one study with 2 exports is not double-counted.
- **100% `output_contract` Compliance**: Populate every required key from `/input/case.json`'s `output_contract`.

### Step 3: Build Verified Deliverables & Run Independent Audit

```bash
python3 "$SKILL_DIR/scripts/run.py" \
  --input /input --work /app/work --out /app/output \
  --plan /app/work/synthesis_plan.json

python3 "$SKILL_DIR/scripts/validate.py" \
  --input /input --work /app/work --out /app/output
```

Outputs under `/app/output/`:
- `result.json`, `plan.md`, `synthesis.md`, `evidence.jsonl`, `claims.jsonl`, `screening.jsonl`, `evidence_matrix.csv`, `coverage.csv`, `operations.jsonl`, `audit_report.json`.

Fix any errors or unmatched quotes flagged by `validate.py` and re-run until `ok: true`.

## Self-Test (Synthetic Fixtures Only)

```bash
python3 -B "$SKILL_DIR/scripts/selftest.py"
```
