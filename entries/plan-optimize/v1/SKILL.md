---
name: experiment-protocol-builder
description: Turn a research objective and stated constraints into a schedulable experiment protocol with testable hypotheses, operational variables, controls, sample-size arithmetic, materials/equipment, dependency-aware steps and timing, decision rules, stopping rules, safety/ethics confirmations, and three versioned candidate plans. Trace hypothesis-variable-control-sample-step-decision-risk links, give every candidate parameter a basis/source/re-check, separate risks/alternatives and exceptions/uncertainties/missing inputs, validate measurement feedback, preserve reasoned revision evidence, and run structured preflight with optional offline Opentrons simulation. Separate facts from assumptions and confirmations; self-check every output_contract field; never invent catalogue numbers, prices, measurements, approvals, bookings, quotes, or simulation passes. Use for protocol generation/refinement, experimental design, controls, sample size, procedure, timeline, resource/risk plans, candidate versions, or measurement-driven plan updates.
---

# Experiment protocol generation and refinement

This Skill converts a research goal into a protocol that can be scheduled and
reviewed, not a textbook table of contents. It writes operational definitions,
controls that exclude named confounders, sample-size arithmetic from the stated
inputs, materials/equipment tied to the supplied information, a dependency DAG
with timing, parameter limits, stopping rules, safety/ethics confirmations and
three versioned plans. A design ledger links each hypothesis to variables,
controls, sample allocation, steps, decision gates and risks. Measurement rows
can drive a later, reasoned revision only after unit/domain/QC checks. Missing
catalogue numbers, prices, approvals and simulation evidence stay missing; they
are not filled with plausible values.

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
| `protocol.md` | full protocol with 15 sections and tables |
| `protocol.json` | structured protocol plus decision rules, design ledger, feedback, revision and preflight |
| `effective_case.json` | exact effective input after any finalize overrides |
| `design_ledger.json` | hypothesis → variables → controls → sample → steps → decision → risks |
| `feedback_loop.json` | parameter/target/constraint schema, measurement rows, unit/domain/QC verdicts and next action |
| `revision_log.json`, `revision.md` | JSON-pointer before/after diffs, reason, evidence, plan impact and conclusion scope |
| `preflight.json`, `preflight.md` | machine-readable structural errors, open execution confirmations and simulation-evidence status |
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
| `candidate_provenance.csv` | per-candidate parameter value, unit, basis/formula, source locator, status and re-check |
| `risks_and_alternatives.json`, `alternatives.csv` | risk register paired with alternative paths, triggers, fallback version and plan fallbacks |
| `exceptions_and_uncertainties.json`, `exceptions.csv`, `uncertainties.csv`, `missing_inputs.csv` | separate structural/input exceptions, open uncertainties and absent inputs |
| `candidate_plans/V*.md` | one page per version with parameter provenance, risk alternatives and registers |
| `result.json` | case id, status, contract fields, per-field contract self-check, counts, evidence, exceptions, uncertainties, missing |

## Workflow

### 1. Build the baseline protocol

```bash
python -B /skills/weekly-skill/scripts/run.py \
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
Read `exceptions_and_uncertainties.json` (or the separate CSVs) to see structural
exceptions, open uncertainties and missing inputs side by side, and
`candidate_provenance.csv` to check each candidate parameter's basis, source
locator and re-check. `contract_compliance.checks[]` in `result.json` records
each declared `output_contract` field, expected type, mapped path and status;
unmapped, null or wrong-type fields are explicit, never silently accepted.

### 3. Add measurement feedback and refine

For each executed configuration, add either a flat BayBE-like row or nested
`parameters`/`targets`. Include every declared independent parameter and target,
actual values (not assigned values alone), optional `units` and explicit `qc_pass=true`.
Never invent pending or failed measurements. Rows with missing/non-finite fields,
incompatible units, out-of-domain parameters, pending/planned status, failed QC or
unconfirmed QC are quarantined; unresolved domains remain an expert confirmation. Constraints are preserved and are not declared
satisfied without a separate check.

Save `/app/work/protocol_overrides.json` with corrected fields (same shape as
`case.json`, deep-merged; lists are replaced) and a `_revision` envelope:

```json
{
  "_revision": {
    "reason": "Why this change is needed",
    "evidence": [{"source": "measurement/source file", "locator": "row, page or record ID"}],
    "conclusion_scope": "What changes and what must not be inferred"
  },
  "budget": 250,
  "measurements": [{"dose": 10, "response": 1.25, "qc_pass": true}]
}
```

Then rerun:

```bash
python -B /skills/weekly-skill/scripts/run.py ... --stage finalize --work /app/work
```

The three candidate versions are regenerated; no previous answer is reused.
`revision_log.json` and `result.change_records` retain exact JSON-pointer diffs,
reason, evidence, before/after plan signatures and conclusion-scope impact.
Changed inputs without reason/evidence/explicit conclusion scope fail independent
validation. Measurement revisions must link each accepted row to evidence, and
explicit review requests require a changed-path response or reasoned no-change
disposition. The `effective_case.json` artifact binds the revision to the actual
regenerated plan.
This dependency-light Skill does **not** silently fit BayBE or claim an optimized
recommendation; a separate recommender can consume validated rows and must
recheck all domains/constraints.

### 4. Simulate automation offline when applicable

For an explicit Opentrons protocol, write clear deck/labware/instrument,
source/destination, volume and transfer parameters in the relevant steps. Run:

```bash
python -B /skills/weekly-skill/scripts/opentrons_simulate.py \
  --protocol /app/work/protocol.py \
  --out /app/work/opentrons_simulation.json \
  --runlog /app/work/opentrons_runlog.txt
```

The optional `opentrons` package must already be installed in a compatible Python
environment. The utility uses `opentrons.simulate.simulate`, writes a runlog and
returns nonzero for missing input, unavailable dependency or simulation failure.
It never runs hardware. On the next `run.py`, preflight verifies the pass status
and protocol/runlog hashes. A missing/failed pass is disclosed, never fabricated;
a simulation pass is not calibration, safety approval or execution authorization.

### 5. Validate

```bash
python -B /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
python -B /skills/weekly-skill/scripts/selftest.py
python -B /skills/weekly-skill/scripts/finalist_regression.py
```

`validate.py` independently checks sample-size arithmetic, DAG/dependency
integrity, critical path, three versions, cost arithmetic, missing
catalogue/price handling, safety/ethics fields and contract preservation. It
also recomputes ledger links, measurement acceptance, original/effective input
hashes and revision diffs, verifies preflight counts/semantics, checks every
candidate has complete parameter provenance with a re-checkable total, checks
risk/alternative and plan-fallback registers, and cross-checks the separate
exception/uncertainty/missing registers against JSON and CSV artifacts.
Structural errors and reasonless/evidence-free revisions fail; open execution
confirmations remain visible warnings because `execution_ready` is always false.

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
   Supplied scalars must be finite and within mathematical domains. Embedded units,
   booleans, NaN/Inf, incomplete method pairs and multiple competing methods return
   `input_error`; alpha=0.05/power=0.8 defaults apply only when those fields are absent.
5. **Materials/equipment.** Quantities, units, catalogue and price only from the
   input. Missing catalogue → `null`; missing quantity/price or mixed currencies →
   unknown total cost and `partial_unknown_resource_inputs`. Known subtotals remain
   visible but are not affordability claims. No invented vendor, SKU or quote.
6. **Steps and timing.** A dependency DAG; earliest start = max predecessor
   finish; finish = start + effective duration + wait. `per_sample` work is unit
   duration × candidate total n; critical paths are reported in execution order.
   Explicit `s/min/h/d` are converted with declared units; bare `duration` is
   minutes and `wait_days` is calendar days. Unknown total n, invalid dependencies,
   negative times and incompatible units leave the schedule unresolved.
7. **Parameter ranges.** From the supplied domains; out-of-range action is
   "stop; do not extrapolate" unless a rule says otherwise.
8. **Risks/stopping.** Failure modes with likelihood/impact, detection, mitigation,
   stop rule and alternative path; unevaluated fields stay `to_confirm`. Human
   escalation covers safety events, approval lapse or out-of-range parameters.
9. **Safety/ethics.** Hazards with SDS/PPE/waste; human/animal involvement;
   approval status/ID/consent. Missing approval is a blocking confirmation.
10. **Data management.** Raw location, naming, backup, access, retention,
    analysis-script version and metadata fields.
11. **Three versions.** V1 screening (one batch), V2 confirmatory (two independent
    batches), V3 high-information (1.5× n/group/batch, three independent batches).
    All retain the declared primary arms. Compare n, power, dependency schedule,
    cost/currency and resource availability; recommend the highest-information
    version only with a known in-budget cost, target power and no declared resource
    or deadline conflict. Otherwise select V2 as a disclosed fallback, not as proof
    of affordability or feasibility.
12. **Facts vs assumptions.** Every row in `assumptions.csv` is `fact`,
    `assumption` or `to_confirm` with a source and impact. `execution_ready` is
    always `false`; external human authorization is outside this Skill.
13. **Decision and feedback.** A linked decision rule states primary contrast,
    statistical/effect/QC gates and invalid-run semantics. Non-significance is
    not equivalence; failed controls are not a negative biological result.
    Parameters, targets and constraints remain distinct. Measurement feedback
    follows propose → execute → record → validate → revise → preflight.
14. **Revision evidence.** Finalize preserves original/effective hashes and exact
    diffs with reason, evidence and conclusion-scope impact. Resource changes do
    not silently broaden the estimand; measurement changes use accepted rows only.
15. **Structured preflight.** Unique IDs, existing dependencies, acyclicity,
    explicit durations/parameters/resources, decision/sample/control/safety gates,
    measurement validity and automation evidence are separate checks. `error`
    means invalid structure; `warning` means an open execution confirmation.
    Neither category is hidden by an overall narrative pass.
16. **Parameter provenance and registers.** Every candidate records n, arms,
    batches, total n, power, duration, cost, budget/deadline flags, information
    score and recommendation with unit, basis/formula, source locator, status
    and a re-check. Risks are paired with alternative paths and plan fallbacks;
    exceptions, uncertainties and missing inputs are separate lists, not one
    prose bucket.
17. **Output-contract self-check.** Each declared `output_contract` field is
    checked for presence, expected type, enum (when supplied), null status and
    mapped payload path; `contract_compliance.checks[]` exposes each verdict.
    Nested contract paths, unmapped fields and type/enum errors remain visible
    and make the result `partial`.

Method notes and source links for the BayBE-style feedback schema, offline
Opentrons simulation, provenance/registers and contract self-check are in
`references/method.md` sections 12–17.

### Quality bar

- A lab manager can schedule the steps and see the critical path.
- Every number is either from the input or from a documented formula.
- The three versions differ in stated design choices and arithmetic.
- Every candidate value points to a basis, source locator, status and re-check.
- Risks/alternatives, exceptions, uncertainties and missing inputs are listed separately.
- Every declared `output_contract` field has a visible self-check verdict.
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
| Unit mismatch | keep original; reject the feedback row; no silent conversion |
| Incomplete/non-finite/out-of-domain/QC-failed-or-unconfirmed measurement | quarantine row; preflight structural error; do not update from it |
| Revision without reason/evidence/conclusion scope or feedback links | preserve diff and mark incomplete; independent validator exits 1 |
| Duplicate IDs/unknown dependencies/cycles | preflight error; no critical path for cycles; validator exits 1 |
| Opentrons package/protocol/runlog missing | explicit unavailable/error evidence; never claim a pass |
| Opentrons simulation failed | preflight structural error; no hardware execution attempted |
| Declared `output_contract` field unmapped or wrong type/enum | record per-field failure in `contract_compliance.checks[]` and exceptions; `partial`; validator exits 1 |
| Candidate parameter has no resolvable basis/source | mark provenance `to_confirm`; required provenance/CSV mismatch makes validator exit 1 |
| Missing catalogue/price/budget/hazard/approval | list separately in `missing_inputs.csv` and `uncertainties.csv`; never fill silently |

## Limits

- The Skill does not execute, book, order or obtain approvals.
- A planning scenario is not a vendor quote, a confirmed booking, a safety
  approval or a measured future response.
- Sample-size formulas assume the stated design and distribution; they are not a
  guarantee of power.
- The generic step template must be replaced with the lab's SOP before execution.
- Validated measurement rows are not, by themselves, a Bayesian update or an
  optimized next recommendation. No BayBE model is fitted implicitly.
- Offline robot simulation checks protocol execution logic only; it does not
  verify physical calibration, liquid behaviour, collisions in every circumstance,
  biological validity or safety.
- A preflight pass does not execute, approve or authorize an experiment.

## Minimal synthetic example

`examples/mini_case.json` (barley drought, two arms, effect size 0.5, SD 1.0,
materials with one known and one missing price, equipment, 6 steps, budget):

- n/group 63, total 126, power 0.8;
- 3 candidate versions;
- known cost partial because the vehicle price is missing;
- timeline critical path S01→S02→S03→S04→S05→S06;
- 2 confirmation items;
- `execution_ready: false`;
- one linked design-ledger row and explicit decision gates;
- `awaiting_measurements` feedback state and no implicit recommendation;
- structural preflight passes with disclosed open confirmations;
- contract self-check passes for all declared fields;
- 12 provenance rows per candidate (36 total), with V2 total n = 63×2×2 = 252;
- risk/alternative register, plan fallbacks, separate exception/uncertainty/missing
  registers (0 exceptions, ≥2 uncertainties, 2 missing material fields here).

Reproduce the public commands and verify these invariants in one step:

```bash
python -X utf8 -B examples/reproduce.py
# or: python -X utf8 -B examples/reproduce.py --out ./example_run
```

An objective-only case returns `partial` with a sensitivity grid, a generic
step template and separate missing/uncertainty registers. See
`examples/expected.md`.
