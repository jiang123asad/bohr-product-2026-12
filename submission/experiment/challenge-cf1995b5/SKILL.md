---
name: experiment-protocol-builder
description: Turn a research objective and stated constraints into a schedulable experiment protocol with testable hypotheses, operational variables, controls, sample-size arithmetic, materials/equipment, dependency-aware steps and timing, parameter ranges, stopping rules, safety/ethics confirmations, data management, and three versioned candidate plans. It separates facts from planning assumptions and items to confirm, never invents catalogue numbers or prices, and never claims approvals/bookings/quotes exist. Use when a task asks for a protocol, experimental design, controls, sample size, procedure, timeline, resource plan, risk plan, or versioned candidate plans.
---

# Experiment protocol generation and refinement

This Skill converts a research goal into a protocol that can be scheduled and
reviewed, not a textbook table of contents. It writes operational definitions,
controls that exclude named confounders, sample-size arithmetic from the stated
inputs, materials/equipment tied to the supplied information, a dependency DAG
with timing, parameter limits, stopping rules, safety/ethics confirmations and
three versioned plans. Missing catalogue numbers, prices and approvals stay
missing; they are not filled with plausible values.

## When to use

Use when the input contains:

- an objective/hypothesis and a study design or constraints;
- factors, outcomes, arms, sample size/effect size, materials, equipment, steps,
  budget, timeline, hazards or ethics status;
- a request for a protocol, experimental plan, controls, sample size, procedure,
  timeline, risk plan, or candidate versions.

Typical triggers: `write a protocol`, `experimental design`, `controls`,
`sample size`, `procedure`, `timeline`, `risk plan`, `实验方案`, `实验设计`,
`对照`, `样本量`, `流程`, `排期`.

Do not use for: executing the experiment, statistical analysis, or claiming
that a planning scenario is an approved lab protocol.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | objective, hypotheses, design/arms, factors, response, sample_size, materials, equipment, steps, budget, risks/hazards, ethics, contract |
| `/input/task.md` | no | additional constraints or emphasis |
| supplied SOPs/dictionaries | optional | durations, units, catalogues, prices |

The script adapts to common keys and keeps unknown fields as `to_confirm`.

## Outputs

| File | Purpose |
|---|---|
| `protocol.md` | full protocol with 12 sections and tables |
| `protocol.json` | structured protocol: variables, controls, sample size, materials, equipment, steps, timeline, risks, safety, data management, candidates |
| `variables.csv` | name, role, operational definition, unit, measurement, range/levels, status |
| `controls.csv` | type, purpose, confounder excluded, n, source |
| `materials.csv` | item, spec, supplier, catalogue, quantity, unit price, currency, lead time, source |
| `equipment.csv` | item, model/spec, quantity, day rate, days, lead time |
| `steps.csv` | id, phase, action, equipment/materials, parameters, duration, wait, dependencies, start/finish, critical path, QC |
| `timeline.json` | steps + duration + critical path + acyclic flag |
| `sample_size.json` | method, formula, inputs, n/group, total, power, sensitivity grid |
| `risks.csv` | failure mode, likelihood, impact, detection, mitigation, stop rule |
| `stopping_rules.json` | trigger → action + human escalation |
| `safety.json` | hazards, SDS status, PPE, waste, human/animal involvement, approval status |
| `data_management.md` | raw location, naming, backup, access, retention, script version, metadata |
| `assumptions.csv` | fact / assumption / to_confirm, value, source, impact |
| `candidates.csv` | V1/V2/V3: design, n, batches, power, duration, known cost, budget, recommended |
| `candidate_plans/V*.md` | one page per version |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty |

## Workflow

### 1. Build the baseline protocol

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work
```

The baseline always writes a complete protocol with explicit gaps, so a usable
deliverable exists even when the case is under-specified.

### 2. Review facts vs assumptions

Read `assumptions.csv` and `protocol.md` section 12. Confirm:

- hypothesis direction and decision threshold;
- effect size/SD/CV and alpha/power;
- material catalogue/price/lead time;
- step durations and dependencies;
- hazards/SDS and ethics approval status;
- budget and deadline.

Anything marked `to_confirm` is a blocker for execution, not a value to guess.

### 3. Refine

Save `/app/work/protocol_overrides.json` with corrected fields (same shape as
`case.json`, deep-merged), then rerun:

```bash
python /skills/weekly-skill/scripts/run.py ... --stage finalize --work /app/work
```

The three candidate versions are regenerated; no previous answer is reused.

### 4. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` checks the sample-size arithmetic, DAG acyclicity, critical path,
three versions, cost arithmetic, missing catalogue/price handling, safety/ethics
fields and contract preservation.

## Method and rubric

1. **Objective → hypothesis.** A testable hypothesis names the comparison,
   outcome, direction and decision threshold. If absent, it is kept as
   `to_confirm`; the Skill does not invent a direction.
2. **Variables.** Each variable has a role (independent/dependent/confounder),
   operational definition, unit, measurement and range/levels. Missing
   definitions are `to_confirm`.
3. **Controls.** Negative/vehicle, positive/reference, and design controls
   (randomisation, blocking, blinding). Each control states the confounder it
   excludes. A plan with only a negative control is not "complete".
4. **Sample size.** Formula-based, not a default:
   - two-group mean: `n/group = 2(z_{1-α/2}+z_{power})² σ²/Δ²`, finite-population
     correction when N is supplied;
   - two-proportion: `[z*sqrt(2p̄(1-p̄)) + z_power*sqrt(p1(1-p1)+p2(1-p2))]² /
     (p1-p2)²`;
   - standardised: `2(z... )² / (relative effect / CV)²`;
   - if no effect size/SD/CV: a 3×3 sensitivity grid (CV 0.1/0.2/0.3 × relative
     effect 20/30/50%), not a single fabricated n.
5. **Materials/equipment.** Quantities, units, catalogue and price only from the
   input. Missing catalogue → `null`; missing price → `null` and the cost is
   `partial_unknown_prices`. No invented vendor, SKU or quote.
6. **Steps and timing.** A dependency DAG; earliest start = max predecessor
   finish; finish = start + duration + wait. The critical path is the longest
   path. Durations only from the input; a generic template is labelled.
7. **Parameter ranges.** From the supplied domains; out-of-range action is
   "stop; do not extrapolate" unless a rule says otherwise.
8. **Risks/stopping.** Failure modes with detection, mitigation and a stop rule;
   human escalation for safety events, approval lapse or out-of-range parameters.
9. **Safety/ethics.** Hazards with SDS/PPE/waste; human/animal involvement;
   approval status/ID/consent. Missing approval is a blocking confirmation.
10. **Data management.** Raw location, naming, backup, access, retention,
    analysis-script version and metadata fields.
11. **Three versions.** V1 screening (fewer levels/batches), V2 confirmatory
    (full levels, 2 batches), V3 high-information (more replicates/batches).
    Compare n, power, duration, known cost, unknown prices and budget; recommend
    the highest-information version that is within a **known** budget and meets
    target power. If no version has a fully known in-budget cost (for example a
    missing vehicle price), default to the confirmatory V2 and disclose the
    unknown cost rather than treating unknown as affordable.
12. **Facts vs assumptions.** Every row in `assumptions.csv` is `fact`,
    `assumption` or `to_confirm` with a source and impact. `execution_ready` is
    always `false` until confirmations close.

### Quality bar

- A lab manager can schedule the steps and see the critical path.
- Every number is either from the input or from a documented formula.
- The three versions differ in stated design choices and arithmetic.
- No catalogue number, price, approval or booking is invented.
- The protocol says what it does not know.

## Failure handling

| Situation | Action |
|---|---|
| No objective | `status: empty` |
| No hypothesis | keep as `to_confirm`; do not invent direction |
| No effect size/SD | sensitivity grid; `status: partial` |
| No steps | generic phase template, labelled; `partial` |
| Missing catalogue/price | null + `to_confirm`; cost unknown |
| No budget | affordability unknown |
| No hazards/SDS | safety review incomplete; `partial` |
| Human/animal material | ethics approval blocking; never assume |
| DAG cycle | break/report; timeline not valid |
| No critical path | report; timeline incomplete |
| Unit mismatch | keep original; `to_confirm`; no conversion without a rule |

## Limits

- The Skill does not execute, book, order or obtain approvals.
- A planning scenario is not a vendor quote, a confirmed booking, a safety
  approval or a measured future response.
- Sample-size formulas assume the stated design and distribution; they are not a
  guarantee of power.
- The generic step template must be replaced with the lab's SOP before execution.

## Minimal synthetic example

`examples/mini_case.json` (barley drought, two arms, effect size 0.5, SD 1.0,
materials with one known and one missing price, equipment, 6 steps, budget):

- n/group 63, total 126, power 0.8;
- 3 candidate versions;
- known cost partial because the vehicle price is missing;
- timeline critical path S01→S02→S03→S04→S05→S06;
- 2 confirmation items;
- `execution_ready: false`.

An objective-only case returns `partial` with a sensitivity grid and a generic
step template. See `examples/expected.md`.
