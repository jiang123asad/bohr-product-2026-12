---
name: bounded-experiment-optimizer
description: "Design source-grounded, constraint-verified experimental parameter optimization plans over finite factor domains, compute exact prospective resource/price/booking contract arithmetic, compare 3 versioned candidate plans with baseline controls and stopping criteria, and estimate a constrained optimum only when measured response data support a fitted model. Never claims prospective planning scenarios as actual labs, vendor quotes, safety approvals, or unmeasured future responses. Triggers: 实验参数优化, 约束优化, 实验方案设计, 可行域约束, 响应面, 预约与成本核算, bounded parameter optimization, DoE, response surface, feasible domain."
---

# Source-Grounded Bounded Experiment Parameter Optimization (v3.0 Zero-Clobber)

Produces an executable, deterministically verified experimental parameter optimization plan grounded in supplied scientific literature/SOPs and prospective organizer resource/price/booking contracts. Every control factor has an explicit finite domain, every candidate point in all 3 versioned plans (`V1` screening, `V2` balanced response-surface/trade-off, `V3` high-coverage/confirmation) passes 100% of hard equipment/material/safety inequality constraints, exact booking-block and consumable costs are audited in Python, and a predicted response optimum is reported **only** when measured response data exist and fit a bounded quadratic model.

> **Prospective Planning Boundary**: Planning scenarios and organizer resource/price/booking contracts are prospective decision aids — never claimed as actual laboratory execution, live vendor quotes, institutional EHS/ethics safety approvals, or unmeasured future experimental responses.

## When to use

- Designing, comparing, or auditing bounded experimental parameter schemes under equipment operating ranges, material thermal/chemical limits, coupled inequality constraints, and run/cost/time/booking-block caps.
- Balancing competing experimental responses (e.g., yield vs. purity/byproduct/energy) against parallel batch throughput (`batch_size`) and minimum instrument booking blocks (`booking_block_hours`).
- Fitting a bounded quadratic response surface (`NumPy` with pure-Python Gauss-Jordan least-squares & LOOCV fallback) when measured pilot/historical CSV/XLSX data are supplied.
- Do **not** use to simulate unmeasured wet-lab data, extrapolate outside declared factor bounds, or claim safety/ethics sign-off.

## Inputs & Outputs

| Direction | Path | Purpose |
|---|---|---|
| Input | `/input/case.json` (or `/input`), `/input/task.md` | Research objective, factor domains, constraints, prospective booking/price contract, `output_contract` |
| Input | `/input/**` (`.pdf`, `.md`, `.txt`, `.csv`, `.xlsx`, `.json`) | Grounded scientific sources, equipment/material limits, and optional measured response tables |
| Work | `/app/work/briefing.md` | Full scientific source excerpts, prospective booking contract details, and initial domain/data scan |
| Output | `/app/output/result.json` | Unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`), `factors`, `constraints`, `booking_contract`, `plans` (`V1`..`V3`), `design_points`, `response_model`, `optimum`, `risk_and_anomaly_handling`, `confirmations_required`, and 100% of `output_contract` fields |
| Output | `/app/output/optimization.md`, `plans/V1_*.md`..`V3_*.md` | Human-readable parameter optimization report and 3 versioned executable plan sheets |
| Output | `/app/output/design.json`, `design.csv`, `next_runs.csv`, `constraints_check.csv`, `candidates.csv`, `response_model.json`, `validation.json` | Machine-auditable design matrices, per-point constraint proofs, cost comparisons, and validator report |

## Mandatory 3-Step Zero-Clobber Execution Workflow

### Step 1 — Scientific Source & Booking-Contract Intake (`--stage intake`)

Run `--stage intake` first. It extracts all scientific source documents (`.pdf`, `.md`, `.txt`, `.csv`, `.json`), `case.json`, and `task.md` into `/app/work/briefing.md` **without prematurely writing `/app/output/result.json`**:

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage intake
```

### Step 2 — Source-Grounded Domain/Constraint/Plan Extraction & Python Verification

1. Read `/app/work/briefing.md` thoroughly, checking every scientific source PDF/MD and the prospective organizer resource/price/booking contract for:
   - Exact factor names, units, roles, finite bounds/step sizes or discrete levels, and baseline control settings;
   - Coupled equipment, material thermal/pressure/concentration, or safety inequality constraints (e.g., `temperature + 5 * catalyst_pct <= 95`);
   - Prospective booking & cost terms (`setup_cost`, `cost_per_run`, `hours_per_run`, `hourly_rate`, `batch_size`, `booking_block_hours`, `max_runs`, `max_cost`, `max_hours`, `max_days`);
   - Every specific deliverable key requested in `output_contract` and `task.md`.
2. Author `/app/work/enrichment.json` supplying any source-derived/refined `factors`, `constraints`, `booking_contract`, `objectives`, or 3 versioned `plans` (if `case.json` stored them in prose/PDFs or needs domain refinement), plus domain-specific `tradeoff_rationale`, `risk_and_anomaly_handling`, `confirmations_required`, and `contract_fields` (**never set `optimum` when no measured response dataset is fitted!**):

```json
{
  "summary": "Grounded 3 versioned constrained parameter plans (V1/V2/V3) in supplied sources and verified 100% feasibility and booking-block cost arithmetic.",
  "tradeoff_rationale": "V2 captures quadratic temperature-time interaction within the 2-block instrument booking cap and preserves center-point drift controls.",
  "risk_and_anomaly_handling": [
    {
      "risk": "material_thermal_ceiling_proximity",
      "trigger": "Reactor temperature approaches 85 C polymer seal limit or pressure rises >10% above baseline",
      "fallback": "Step down by 1 grid level (80 C) inside feasible interior; abort run and escalate to lab engineer if pressure drift persists."
    }
  ],
  "confirmations_required": [
    "Confirm actual reactor pressure-relief calibration and institutional EHS approval prior to execution (prospective plan is not a safety sign-off).",
    "Confirm actual instrument booking slot availability and reagent lot pricing (organizer contract figures are prospective planning inputs only)."
  ],
  "contract_fields": {},
  "uncertainties": []
}
```

3. Run `--stage finalize` so Python deterministically verifies every candidate point against all AST constraints, computes exact booking-block/reagent costs, fits the quadratic surrogate if measured data exist, and writes all CSV/MD/JSON deliverables:

```bash
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --enrich /app/work/enrichment.json \
  --stage finalize
```

### Step 3 — Independent Constraint & Cost Arithmetic Validation

```bash
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output \
  --report /app/output/validation.json
```

## Method, Arithmetic & Failure-Handling Rubric

| Check / Failure Mode | Deterministic Rule |
|---|---|
| No finite factors in JSON or enrichment | `status: "empty"`, zero fabricated design points |
| Conflicting constraints (`feasible_points == 0`) | `status: "partial"`, reports exact constraint conflict, emits zero unsafe runs, escalates for domain relaxation |
| Supplied candidate plan contains infeasible point | Filters/flags infeasible point (`dropped_infeasible`), never emits out-of-bound run as executable |
| Booking & cost arithmetic | `n_batches = ceil(n_runs / batch_size)`; `raw_hours = setup_hours + n_batches * hours_per_run`; `booked_hours = ceil(raw_hours / block_h) * block_h`; `cost = setup_cost + n_runs * cost_per_run + booked_hours * hourly_rate` |
| No measured response dataset (`n < p + 2`) | `response_model.status = "no_data"` / `"insufficient_data"`, `optimum = null`, `design.csv` has **no** predicted response column |
| Measured dataset supplied (`n >= p + 2`) | Fits quadratic OLS + LOOCV RMSE + 95% CI, selects optimum strictly from constrained `feasible_grid` |
| Missing price or budget cap | Reports `cost_known: null` / `within_all_budgets: null` honestly instead of inventing vendor quotes |

**Limits**: Prospective planning and mathematical verification only; never executes hardware, books instruments, issues EHS/IRB approvals, or predicts unmeasured wet-lab responses without data. Run `python -B "$SKILL_DIR/scripts/selftest.py"` for synthetic verification (`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`).
