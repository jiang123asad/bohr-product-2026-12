---
name: frontier-trend-intelligence
description: "Conduct rigorous, auditable research-frontier and trend analysis over a finite multi-source literature corpus (PDFs, Markdown, JSON, CSV), delivering calibrated temporal trends with date-basis disclosure, topic evolution with terminology-drift tracking, multi-criterion representative works (never citation-only), 6-dimension conflict decomposition, evidence-backed research gaps separated from corpus bounds, prospective search protocols, bounded proposal constraint verification, and zero-warning forensic auditing. Triggers include 研究前沿, 趋势分析, 主题演化, 术语漂移, 代表性工作, 研究空白, 时间切片, 拐点识别, frontier analysis, trend analysis, topic evolution, research gaps."
---

# Research Frontier & Trend Analysis

Deliver a decision-ready, independently verifiable frontier and trend analysis over the supplied finite corpus. Always author `/app/output/result.json` directly to match the exact `case_id`, `output_contract` schema, and deliverables in `/input/case.json` and `/input/task.md`.

## 1. Fast Forensic Intake & Overview (Turns 1–3)

1. Run one-shot forensic intake and compact full-corpus overview (never touches `/app/output/result.json`):
   ```bash
   python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work intake
   python3 /skills/weekly-skill/scripts/toolkit.py --work /app/work summary-all --lines 20
   ```
2. Read `/input/case.json`, `/input/task.md` (if present), and `/app/work/briefing.md`.
3. Read full source files efficiently in batches (`toolkit.py read-batch F001 F002 F003 F004 --max-lines 90`) and locate exact dates, methods, terminology shifts, conflicting results, and stated limitations via `toolkit.py find` / `read`.
4. Create `/app/output/result.json` early with exact `case_id` and every `output_contract` field, updating atomically.

## 2. Core Analytical Protocol (All 4 Trend Deliverables + All 3 Multi-Source Case Modes; See `references/rubric-and-method.md`)

1. **Problem Decomposition, Denominator Reconciliation & Prospective Protocol (`plan.md`)**
   - Decompose the topic into sub-questions covering temporal trends, thematic evolution, representative milestones, conflicts, and research gaps.
   - Account for EVERY supplied record (`total_records` vs `unique_works` vs `dated_works` vs `missing_year/inaccessible`), deduplicating duplicate exports/preprints so each work is counted once.
   - Disclose exact date basis (`published` vs `online_first` vs `preprint`) and explain how date conventions affect annual counts.
   - Include a reusable **prospective search & screening protocol** (database-specific Boolean queries, date/language filters, inclusion/exclusion rules, stopping criteria) clearly marked `prospective_protocol` (`live_search: false`).

2. **Deterministic Temporal Trends & Method Shifts (`time_series.csv`)**
   - Compute exact annual counts, corpus shares (corpus as denominator, `field_wide: false`), early-vs-late window splits, and method-family shifts deterministically via:
     ```bash
     python3 /skills/weekly-skill/scripts/toolkit.py check-trends --meta /app/work/corpus_meta.json
     ```
   - Distinguish small-corpus discrete fluctuations from genuine inflection signals; exclude missing-year records explicitly without imputing years.

3. **Topic Evolution & Terminology Drift (`topic_evolution.csv`)**
   - Trace theme emergence, growth, merging, splitting, and decline across phases, explaining **when** and **why** shifts occurred using verbatim source quotes.
   - Explicitly map **terminology drift & homonyms** (when a newer label renames an earlier concept or one term splits across subfields) with verbatim anchors from both periods.

4. **Multi-Criterion Representative Works (`representatives.csv`)**
   - Select representatives per phase/theme using transparent multi-criteria rules (`assets/trend_rubric.json`): **foundational method origin**, **phase turning point**, **strongest empirical evidence**, **most recent frontier**, and **most cited** (only if citations are supplied). Never rank solely by total citations.

5. **Conflict Decomposition, Evidence-Backed Gaps & Bounded Proposals (`evidence.jsonl`, `claims.jsonl`)**
   - For conflicting findings, align both sides across 6 comparability dimensions (population/system, method, design, comparator, outcome/units, time window) to classify direct contradiction vs heterogeneity.
   - Separate **evidence-backed research gaps** (repeatedly raised unsolved problems, specific regime/scale failures, unresolved conflicts — backed by verbatim quotes!) from **corpus coverage bounds** (`corpus_gap`, `field_wide: false`).
   - If the case includes a **bounded proposal or quantitative constraint scenario**, link every design choice to prior `evidence_ids`, mark thresholds `proposed`, verify all numeric inequalities via `toolkit.py check-constraints --spec /app/work/constraints.json`, and never claim completed experiments or global novelty.
   - Tag every claim as `observed` | `inferred` | `insufficient` | `proposed` with `field_wide: false`, verified `evidence_ids`, and confidence basis.

## 3. Seven-Point Pre-Flight & Zero-Warning Audit (Mandatory Before Finishing)

Verify: (1) exact `case_id` & 100% `output_contract` fields; (2) reconciled denominators & Python-verified annual/window counts; (3) contiguous verbatim quotes with exact `(file_id, page, line_start..line_end)`; (4) conflicts quoted on both sides; (5) multi-criterion representatives & terminology drift covered; (6) `live_search: false`, `field_wide: false`, `global_novelty_claim: false`; (7) companion deliverables (`trends_report.md`, `time_series.csv`, `topic_evolution.csv`, `representatives.csv`, `evidence.jsonl`, `claims.jsonl`) saved in `/app/output/`.

```bash
python3 /skills/weekly-skill/scripts/toolkit.py --input /input --work /app/work --out /app/output audit
```

Fix any error or warning and re-run `audit` until `ok: true` and `zero_warnings: true`.
