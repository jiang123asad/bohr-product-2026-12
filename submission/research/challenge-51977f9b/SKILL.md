---
name: systematic-review-prisma
description: Execute an auditable systematic literature review over a finite multi-source corpus: translate the research question into executable database-specific Boolean search strategies (clearly separating executed snapshot logs from prospective protocols), freeze versioned clause-level inclusion/exclusion criteria with precedence rules, run deterministic deduplication and two-stage screening (Title/Abstract then Full-Text PDF) with per-record reasons and locators, reconcile PRISMA 2020 flow counts automatically, extract structured data and perform design-appropriate quality/risk-of-bias appraisal (RoB 2, ROBINS-I/NOS, AMSTAR-2, or experimental rubric), synthesize evidence with conflict matrices and bounded research gaps, and verify every PRISMA equation and verbatim quote independently. Triggers include 系统性文献综述, 检索式, 纳排标准, 筛选记录, 质量评价, 偏倚风险, PRISMA, 证据回链, systematic review, Boolean query, screening log, risk of bias, RoB, PRISMA flow.
---

# Reproducible Systematic Literature Review & PRISMA 2020 Engine

An agent-assisted, protocol-governed systematic review Skill. It eliminates the classic LLM systematic-review failures (vague keyword strings instead of executable Boolean queries, silently relaxed eligibility rules, missing exclusion reasons, unreconciled PRISMA numbers, superficial "quality is high" appraisal, and unanchored review claims) by pairing **forensic full-text PDF intake** (`intake.py`), **DeepSeek semantic screening & design-specific RoB appraisal**, **deterministic PRISMA-equation reconciliation** (`run.py`), and **strict independent verification** (`validate.py`).

## Core Execution Workflow (Follow in Exact Order)

```bash
SKILL_DIR=/skills/weekly-skill
```

### Step 1: One-Shot Forensic Intake & Full-Text Inspection

```bash
python3 "$SKILL_DIR/scripts/intake.py" \
  --input /input --work /app/work --out /app/output \
  --challenge-id challenge-51977f9b intake

python3 "$SKILL_DIR/scripts/intake.py" --work /app/work dump --max-chars 5000
```

Read `/app/work/briefing.md`, `/input/case.json`, and `/input/task.md` (if present). Inspect EVERY supplied record/PDF via `intake.py read` / `find` before deciding eligibility or extracting results.

### Step 2: Write Complete Protocol, Two-Stage Screening, Extraction & RoB Plan (`/app/work/review_plan.json`)

Write `/app/work/review_plan.json`:

```json
{
  "case_id": "<exact case_id from /input/case.json>",
  "review_question": "<PICO/PECO/SPIDER structured research question>",
  "protocol_version": "1.0",
  "live_search": false,
  "dual_human_screening": false,
  "search_strategy": {
    "pico_elements": {"population": "...", "intervention_or_exposure": "...", "comparator": "...", "outcome": "...", "study_design": "..."},
    "queries": [
      {
        "database": "PubMed | Web of Science | Scopus | OpenAlex | Supplied Snapshot",
        "execution_status": "executed_on_snapshot | prospective_protocol",
        "boolean_string": "(\"term A\"[tiab] OR \"MeSH term\"[MeSH]) AND (...)",
        "fields_and_filters": "Title/Abstract, 2018-2026, English/Chinese",
        "segment_rationale": "Explain intent of each Boolean block"
      }
    ],
    "amendments": []
  },
  "eligibility_criteria": {
    "priority_order": ["duplicate_check", "exclusion_clauses_E1..Em", "inclusion_clauses_I1..In"],
    "include": [
      {"clause_id": "I1", "dimension": "population | intervention | comparator | outcome | design | time | language", "rule": "..."}
    ],
    "exclude": [
      {"clause_id": "E1", "dimension": "...", "rule": "..."}
    ],
    "conflict_resolution_rule": "Any matched exclusion clause overrides inclusion; ambiguous records escalate to human review."
  },
  "screening_records": [
    {
      "record_id": "R001",
      "file_id": "F001",
      "work_id": "W001",
      "title": "<exact title>",
      "year": 2024,
      "doi": null,
      "is_duplicate": false,
      "duplicate_of": null,
      "stage1_ta_decision": "include | exclude | duplicate | pending_review",
      "stage1_reason_code": "all_ta_met | E1 | I2_not_met | duplicate | insufficient_info",
      "stage1_reason_text": "...",
      "fulltext_available": true,
      "stage2_ft_decision": "include | exclude | not_applicable | pending_review",
      "stage2_reason_code": "all_ft_met | E2 | fulltext_not_available | not_applicable",
      "stage2_reason_text": "...",
      "final_decision": "include | exclude | pending_review",
      "reviewer_source": "agent_skill_screen",
      "supplied_label_discrepancy": null,
      "evidence": [
        {"file_id": "F001", "page": 1, "quote": "<EXACT verbatim substring supporting this decision>"}
      ]
    }
  ],
  "extracted_studies": [
    {
      "record_id": "R001",
      "work_id": "W001",
      "study_design": "RCT | cohort | experiment | computational | systematic_review",
      "population": "...",
      "intervention": "...",
      "comparator": "...",
      "outcome": "...",
      "sample_size": "...",
      "effect_reported": "...",
      "direction": "increase | decrease | no_effect | mixed | unclear",
      "evidence_ids": ["EV001"]
    }
  ],
  "quality_appraisal": [
    {
      "record_id": "R001",
      "instrument": "RoB 2 | ROBINS-I | NOS | AMSTAR-2 | Experimental-Validity-Rubric",
      "domains": [
        {"domain": "selection_or_randomization", "judgment": "low | some_concerns | high | unclear", "locator": "F001#p2", "quote": "<verbatim quote or explicit not_reported>"}
      ],
      "overall_quality": "high | moderate | low | critical_risk | unclear",
      "impact_on_synthesis": "Explain how this study's bias/quality weights or qualifies the synthesis conclusion."
    }
  ],
  "evidence_records": [
    {"evidence_id": "EV001", "record_id": "R001", "file_id": "F001", "page": 2, "section": "Results", "quote": "<EXACT verbatim substring>"}
  ],
  "conflicts": [
    {"conflict_id": "CF001", "outcome": "...", "evidence_ids": ["EV001", "EV002"], "explanation": "..."}
  ],
  "synthesized_claims": [
    {"claim_id": "CL001", "kind": "observed | inferred | insufficient", "statement": "<bounded vote-count or narrative synthesis — NO fabricated meta-analysis pooling>", "evidence_ids": ["EV001"], "confidence": 0.78, "confidence_basis": ["..."]}
  ],
  "research_gaps": [
    {"gap_id": "G001", "statement": "...", "tested_scope": "...", "next_evidence_needed": "..."}
  ],
  "contract_overrides": {
    "<any extra top-level key required by output_contract>": "<exact typed value>"
  },
  "uncertainty": []
}
```

**Strict PRISMA & Integrity Rules:**
1. Every input record appears EXACTLY ONCE in `screening_records[]` (duplicates stay with `is_duplicate: true`, `stage1_ta_decision: "duplicate"`, `final_decision: "exclude"` — NEVER deleted!).
2. PRISMA 2020 flow counts are computed & audited automatically by `run.py` and `validate.py`:
   - `identified == duplicates_removed + screened_ta`
   - `screened_ta == excluded_ta + pending_ta + fulltext_assessed`
   - `fulltext_assessed == excluded_ft + pending_ft + included`
3. Every `included` study MUST have a row in BOTH `extracted_studies[]` and `quality_appraisal[]`, with missing fields written honestly as `"not_reported"`.
4. NEVER fabricate a live database search (`live_search: false`), dual human screening (`dual_human_screening: false`), or a statistical pooled meta-analysis effect when none was run!

### Step 3: Reconcile PRISMA Flow & Run Independent Audit

```bash
python3 "$SKILL_DIR/scripts/run.py" \
  --input /input --work /app/work --out /app/output \
  --plan /app/work/review_plan.json

python3 "$SKILL_DIR/scripts/validate.py" \
  --input /input --work /app/work --out /app/output
```

Outputs under `/app/output/`:
- `result.json`, `protocol.md`, `synthesis.md`, `prisma_flow.json`, `screening.jsonl`, `screening.csv`, `extraction.csv`, `risk_of_bias.csv`, `evidence.jsonl`, `claims.jsonl`, `operations.jsonl`, `audit_report.json`.

Fix any PRISMA mismatch or unmatched verbatim quote flagged by `validate.py` until `ok: true`.

## Self-Test (Synthetic Fixtures Only)

```bash
python3 -B "$SKILL_DIR/scripts/selftest.py"
```
