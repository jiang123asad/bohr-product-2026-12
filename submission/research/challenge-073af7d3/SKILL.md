---
name: frontier-trend-intelligence
description: Perform auditable research-frontier and trend analysis over a finite multi-source paper corpus (PDFs, JSON, CSV, Markdown), delivering all four core artifacts — calibrated temporal trends with date-basis disclosure, topic evolution with terminology-drift tracking, multi-criterion representative works (never citation-only), and evidence-backed research gaps separated from corpus omissions — plus problem decomposition, retrieval coverage/prospective protocol, passage-level verbatim evidence back-links, conflict decomposition, bounded corpus-scoped claims (field_wide=false), and independent audit. Triggers include 研究前沿, 趋势分析, 主题演化, 术语漂移, 代表性工作, 研究空白, 时间切片, 拐点识别, frontier analysis, trend analysis, topic evolution, research gaps, corpus landscape.
---

# Research Frontier & Trend Analysis Engine

An agent-assisted, forensic-grounded frontier & trend analysis Skill for finite multi-source corpora. Unlike shallow keyword-count scripts that misread PDFs or equate "most cited" with "representative", this Skill reads **every actual source file** (PDF/DOCX/MD/JSON/CSV), computes **exact deterministic temporal statistics** with explicit date-basis口径 disclosure (`publication_year` vs `preprint`/`online`), tracks **topic emergence/merge/split/decline & terminology drift**, selects **multi-criterion representative works** per phase, decomposes **conflicting evidence**, separates **evidence-backed research gaps** from **corpus retrieval bounds**, and independently verifies every verbatim quote, count, and `output_contract` field.

## Core Execution Workflow (Follow in Exact Order)

```bash
SKILL_DIR=/skills/weekly-skill
```

### Step 1: One-Shot Forensic Intake & Full-Text Inspection

```bash
python3 "$SKILL_DIR/scripts/intake.py" \
  --input /input --work /app/work --out /app/output \
  --challenge-id challenge-073af7d3 intake

python3 "$SKILL_DIR/scripts/intake.py" --work /app/work dump --max-chars 5000
```

Read `/app/work/briefing.md`, `/input/case.json`, and `/input/task.md` (if present). Use `intake.py read <file_id> --start N --end M` and `intake.py find "<phrase>"` to verify exact publication years, methods, terminology changes, contradictory results, and stated unsolved limitations directly in the real source texts.

### Step 2: Semantic Frontier & Trend Plan (`/app/work/trend_plan.json`)

Write `/app/work/trend_plan.json` covering ALL 6 mandatory elements (`problem_decomposition`, `retrieval_coverage`, `evidence_records`, `conflicts`, `synthesized_claims`, `research_gaps`) AND ALL 4 trend deliverables (`time_trends`, `topic_evolution`, `representative_works`, `research_gaps`):

```json
{
  "case_id": "<exact case_id from /input/case.json>",
  "topic": "<exact research topic>",
  "date_basis_disclosure": "Explicitly state whether years reflect journal publication, online-first, or preprint dates and note any missing-year or preprint/published overlap.",
  "problem_decomposition": [
    {"sub_question_id": "SQ1", "question": "...", "target_dimension": "temporal_trend | topic_evolution | representative_works | conflicts | research_gaps"}
  ],
  "retrieval_coverage": {
    "corpus_records_total": 10,
    "unique_works_total": 9,
    "year_span_observed": [2019, 2025],
    "live_search_executed": false,
    "scope_bounds": "Finite supplied corpus snapshot; all shares and trends use this corpus as denominator (field_wide=false).",
    "prospective_search_protocol": {
      "databases": ["PubMed", "Web of Science", "OpenAlex"],
      "boolean_query": "(...) AND (...)",
      "date_window": "...",
      "exclusion_rules": ["..."]
    }
  },
  "papers": [
    {
      "paper_id": "P01",
      "file_id": "F001",
      "title": "<exact title>",
      "year": 2023,
      "date_basis": "published | preprint | online_first | unknown",
      "venue": "<venue or not_reported>",
      "primary_theme": "<controlled theme id>",
      "secondary_themes": [],
      "method_family": "<normalized method family>",
      "citations": null,
      "duplicate_of": null,
      "terminology_used": ["<exact term in paper>"],
      "key_finding": "<concise grounded finding>"
    }
  ],
  "themes": [
    {
      "theme_id": "T1",
      "label": "<human-readable theme>",
      "evolution_pattern": "emerging | growing | stable | merging | splitting | declining",
      "phase_transitions": "Explain WHEN and WHY the theme emerged, shifted, merged, split, or declined within the corpus.",
      "terminology_drift": [
        {"earlier_term": "...", "later_term": "...", "homonym_warning": "...", "evidence_ids": ["EV001"]}
      ]
    }
  ],
  "representative_works": [
    {
      "paper_id": "P01",
      "phase_or_theme": "early | mid | late / T1",
      "criteria": ["foundational_method_origin | turning_point | highest_evidence_strength | most_recent_frontier | most_cited_reported"],
      "selection_rationale": "Why this work is representative under explicit non-citation-only criteria",
      "evidence_ids": ["EV001"]
    }
  ],
  "evidence_records": [
    {
      "evidence_id": "EV001",
      "paper_id": "P01",
      "file_id": "F001",
      "page": 1,
      "line_start": 10,
      "line_end": 14,
      "section": "Abstract",
      "quote": "<EXACT verbatim substring from text_cache>",
      "supports_dimension": "temporal_trend | topic_evolution | representative_work | conflict | research_gap"
    }
  ],
  "conflicts": [
    {
      "conflict_id": "CF001",
      "topic_or_metric": "...",
      "side_a_evidence_ids": ["EV001"],
      "side_b_evidence_ids": ["EV002"],
      "classification": "direct_contradiction | methodological_heterogeneity | scale_or_population_shift",
      "explanation": "Why the two findings diverge without silently dropping either side."
    }
  ],
  "research_gaps": [
    {
      "gap_id": "G001",
      "gap_type": "repeatedly_unsolved_problem | method_failure_regime | unresolved_conflict | corpus_coverage_gap",
      "statement": "<bounded gap statement>",
      "supporting_evidence_ids": ["EV003"],
      "tested_scope_and_exclusions": "What was actually checked in the corpus; explicitly states absence here does NOT prove global absence.",
      "next_evidence_needed": "Concrete study or search needed to resolve this gap."
    }
  ],
  "synthesized_claims": [
    {
      "claim_id": "CL001",
      "kind": "observed | inferred | insufficient | proposed",
      "statement": "<bounded claim explicitly scoped to the supplied corpus>",
      "evidence_ids": ["EV001"],
      "field_wide": false,
      "confidence": 0.80,
      "confidence_basis": ["3 independent works in corpus; verified verbatim locators"]
    }
  ],
  "contract_overrides": {
    "<any extra top-level key required by output_contract>": "<exact typed value>"
  },
  "uncertainty": []
}
```

**Non-negotiable scientific guardrails:**
- **Never equate "top search results" with "frontier" or "highest citations" with "representative"**: always cover early foundational/method-origin works alongside recent turning points and high-evidence studies.
- **Never equate "not found in corpus" with "nobody studied this"**: distinguish `repeatedly_unsolved_problem` / `method_failure_regime` / `unresolved_conflict` (backed by verbatim quotes!) from `corpus_coverage_gap`.
- **Always enforce `field_wide: false` and `live_search: false`** on finite snapshots!
- **Fill 100% of `output_contract` keys** via `contract_overrides` or standard fields.

### Step 3: Compute Deterministic Time-Series Stats & Run Independent Audit

```bash
python3 "$SKILL_DIR/scripts/run.py" \
  --input /input --work /app/work --out /app/output \
  --plan /app/work/trend_plan.json

python3 "$SKILL_DIR/scripts/validate.py" \
  --input /input --work /app/work --out /app/output
```

Outputs under `/app/output/`:
- `result.json` (all `output_contract` fields + deterministic annual/window time series, theme evolution, representatives, conflicts, gaps, claims, counts, uncertainty, sources)
- `trends_report.md`, `time_series.csv`, `topic_evolution.csv`, `representatives.csv`, `evidence.jsonl`, `claims.jsonl`, `operations.jsonl`, `audit_report.json`

Fix any errors or unmatched verbatim quotes flagged by `validate.py` and re-run until `ok: true`.

## Self-Test (Synthetic Fixtures Only)

```bash
python3 -B "$SKILL_DIR/scripts/selftest.py"
```
