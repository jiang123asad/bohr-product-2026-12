---
name: bounded-experiment-optimizer
description: "Design source-grounded, constraint-verified experimental parameter optimization plans over finite factor domains, compute exact prospective resource/price/booking contract arithmetic, compare 3 versioned candidate plans with baseline controls and stopping criteria, and estimate a constrained optimum only when measured response data support a fitted model. Never claims prospective planning scenarios as actual labs, vendor quotes, safety approvals, or unmeasured future responses. Triggers: 实验参数优化, 约束优化, 实验方案设计, 可行域约束, 响应面, 预约与成本核算, bounded parameter optimization, DoE, response surface, feasible domain."
---

# Source-grounded bounded experiment parameter optimization

Produces an executable, auditable experimental parameter plan grounded in supplied scientific sources and prospective organizer resource/price/booking contracts. Every factor has an explicit finite domain, every candidate run passes all hard equipment/material/safety constraints, three versioned candidate plans (`V1` screening, `V2` response-surface/balanced optimization, `V3` space-filling/validation) are compared with exact booking/cost arithmetic, and a response optimum is reported **only** when measured response data support a fitted surrogate model.

> **Prospective Planning Boundary**: Planning scenarios and organizer resource/price/booking contracts are prospective decision aids — never claimed as actual laboratory runs, live vendor quotes, institutional EHS/ethics safety approvals, or measured future experimental responses.

## When to use

- Designing or auditing experimental parameter sets under equipment limits, material thermal/chemical tolerances, coupled inequality constraints, and run/cost/time/booking-block budgets.
- Comparing 3 versioned candidate plans (`V1`, `V2`, `V3`) across parameter coverage, baseline controls, stopping criteria, reagent + booking-block costs, and turnaround days.
- Fitting a bounded quadratic response surface (`NumPy` or pure-Python stdlib fallback) to historical/pilot measurements to recommend next confirmation runs within the feasible grid.

## Inputs & Outputs

- **Inputs**: `/input/case.json`, `/input/task.md`, scientific source files (`.pdf`, `.md`, `.txt`, `.json`), and optional measured historical data (`.csv`, `.tsv`, `.xlsx`).
- **Outputs** (under `/app/output`):
  - `result.json` (unified outer fields `case_id`, `result`, `evidence`, `status`, `uncertainties` + `factors`, `constraints`, `booking_contract`, `plans`, `design_points`, `response_model`, `optimum`, `risk_and_anomaly_handling`, `confirmations_required`, and 100% of `output_contract` fields)
  - `optimization.md`, `plans/V1_*.md`, `plans/V2_*.md`, `plans/V3_*.md`
  - `design.json`, `design.csv`, `next_runs.csv`, `constraints_check.csv`, `candidates.csv`, `response_model.json`, `validation.json`

## Mandatory 3-Step Execution Workflow

### Step 1 — Finite-Domain Enumeration, Booking Arithmetic & 3-Plan Baseline

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage prepare
```

This discovers all factors (`min/max`, `low/high`, `range`, `bounds`, `levels`), parses all constraints via a restricted AST evaluator, computes exact booking-block & reagent costs, audits/builds the 3 versioned candidate plans, fits the quadratic response model if data exist, writes `/app/output/result.json`, and generates `/app/work/briefing.md`.

### Step 2 — Source-Grounded Rationale, Risk Fallback & Contract Enrichment

Read `/app/work/briefing.md` (including supplied scientific sources and `/input/task.md`). Author `/app/work/enrichment.json` with domain-specific risk/anomaly fallbacks, expert safety/equipment confirmation items, multi-objective trade-off rationale, and any custom `output_contract` fields (never fabricating an optimum when `response_model.status != "fitted"`!):

```json
{
  "tradeoff_rationale": "V2 balances quadratic curvature estimation against the 4-hour instrument booking block limit.",
  "risk_and_anomaly_handling": [
    {
      "risk": "catalyst_deactivation_near_upper_temp",
      "trigger": "Temperature > 55 C with residence time > 2 h",
      "fallback": "Cap temperature at 55 C interior grid point and run center-point activity check."
    }
  ],
  "confirmations_required": [
    "Confirm reactor pressure relief rating and institutional EHS approval prior to execution."
  ],
  "contract_fields": {},
  "uncertainties": []
}
```

Merge and verify:

```bash
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --enrich /app/work/enrichment.json \
  --stage finalize
```

### Step 3 — Independent Constraint, Cost Arithmetic & Contract Validation

```bash
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output \
  --report /app/output/validation.json
```

## Non-Negotiable Scientific & Safety Invariants

1. **100% Feasible Points**: Infeasible candidate points are filtered and logged, never silently clamped or emitted as executable runs. Conflicting constraints with 0 feasible points return `status: partial` and escalate for constraint revision.
2. **No Data -> No Optimum**: Without fitted measured response data (`n >= p + 2`), `optimum` MUST remain `null` and `design.csv` MUST NOT contain invented predicted responses.
3. **Exact Booking Arithmetic**: Setup fees, per-run consumables, parallel batch throughput (`ceil(n_runs / batch_size)`), and minimum instrument booking blocks (`ceil(hours / booking_block_hours)`) are computed deterministically and re-verified by `validate.py`.
