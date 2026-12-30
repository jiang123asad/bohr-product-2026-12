# experiment-protocol-builder

Turn an objective into a schedulable protocol with controls, sample-size
arithmetic, resources, timing, decision rules, risks, safety/ethics confirmations
and three versioned candidate plans. Version 1.3 adds a per-field
`output_contract` self-check, per-candidate parameter provenance, separate
risk/alternative and exception/uncertainty/missing-input registers, and a
one-command synthetic reproduction script, while retaining strict numerical/time
inputs, per-sample scheduling, resource/currency feasibility, design preflight,
feedback-linked revisions, hypothesis-to-evidence traceability and optional
offline Opentrons simulation.

## Run

```bash
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work
# put corrected fields and a reasoned _revision envelope in /app/work/protocol_overrides.json
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage finalize
python -B scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Python 3.10+; no third-party dependency is required for baseline generation or
validation. Use `python -B scripts/selftest.py` for the 76-check end-to-end suite
and `python -B scripts/finalist_regression.py` for 55 focused numerical, unit,
timing, feedback, revision, provenance and contract boundary checks.

## Minimal synthetic example and reproduction

`examples/mini_case.json` is a labelled engineering fixture (barley drought,
two arms, effect size 0.5, SD 1.0, one missing price/catalogue). Reproduce the
public commands, write all artifacts and verify the expected invariants with:

```bash
python -X utf8 -B examples/reproduce.py
# or choose a directory you can inspect:
python -X utf8 -B examples/reproduce.py --out ./example_run
```

Expected invariants are listed in `examples/expected.md`: n/group 63, total 126,
three versions with one recommendation, partial cost (vehicle price missing),
17.12 working days with critical path S01→S06, contract self-check passing,
12 provenance rows per candidate, separated risk/alternative and
exception/uncertainty/missing registers, `execution_ready: false`. These are
software fixtures, not formal case answers or biological results.

## Measurement-aware revision

`feedback_loop.json` distinguishes independent parameters, measured targets and
constraints. Supply one flat or nested record per executed configuration, with
all parameter/target values, optional explicit units and QC status. Only records
with explicit `qc_pass=true` are eligible for revision. Incomplete, non-finite,
unit-incompatible, out-of-domain, pending/planned and QC-failed rows are rejected. The Skill does
not silently run BayBE or invent a next optimized configuration.

Example `/app/work/protocol_overrides.json`:

```json
{
  "_revision": {
    "reason": "Resource update and QC-passed measurement review",
    "evidence": [{"source": "run log", "locator": "batch B1, row 0"}],
    "conclusion_scope": "No inference beyond the declared arms and dose domain"
  },
  "budget": 250,
  "measurements": [{"dose": 10, "response": 1.25, "qc_pass": true}]
}
```

Finalize writes exact before/after JSON-pointer diffs, input hashes, plan impact,
conclusion scope and the effective revised input. Missing revision reason,
evidence or explicit scope is an independent-validation error. Measurement changes
must link every accepted row to operator evidence; explicit reviewer requests
require an action plus changed-path evidence or a reasoned no-change disposition.

## Finalist numerical and feasibility rules

- `alpha`, `power`, `tails`, effect sizes, proportions, quantities and prices are
  finite numeric scalars. Embedded units, booleans, NaN/Inf, incomplete method
  pairs and conflicting sample-size methods produce `input_error`, not defaults.
- Molarity preserves case (`mM` vs `mm`, `µM` vs `µm`). Durations support explicit
  `s/min/h/d`; bare `duration` remains minutes and `wait_days` remains calendar days.
- `per_sample=true` multiplies unit duration by candidate `total_n`. Unknown total
  sample size leaves the schedule unresolved; dependency cycles and negative or
  incompatible times never yield a duration. Critical paths use execution order.
- Cost subtotals never stand in for a fully known total. Missing quantity/price,
  mixed currencies and unavailable resources stay visible. Multi-batch durations
  are lower bounds until repetition/calendar capacity is confirmed.
- Hypothesis testability, randomization/blocking/blinding, decision gates, risks,
  ethics and explicit non-budget constraints are separate preflight checks. No
  optimizer, laboratory booking or real execution is inferred.

## Optional Opentrons simulation

For an explicit automation protocol, document labware/deck positions, pipettes,
source/destination wells, volumes and transfers in step parameters, then run:

```bash
python -B scripts/opentrons_simulate.py \
  --protocol /app/work/protocol.py \
  --out /app/work/opentrons_simulation.json \
  --runlog /app/work/opentrons_runlog.txt
```

This requires a compatible, preinstalled `opentrons` package. It uses offline
`opentrons.simulate.simulate`, never connects to a robot, writes honest
passed/failed/unavailable/error evidence, and hashes the protocol and runlog.
Rerun `run.py` to include the verified evidence in preflight. Simulation is not
calibration, safety approval or execution authorization.

## Outputs

Core protocol artifacts:

- `protocol.md`, `protocol.json`, `effective_case.json`, `result.json`;
- `variables.csv`, `controls.csv`, `materials.csv`, `equipment.csv`, `steps.csv`;
- `timeline.json`, `sample_size.json`, `risks.csv`, `stopping_rules.json`;
- `safety.json`, `data_management.md`, `assumptions.csv`, `candidates.csv`,
  `candidate_plans/V*.md`.

New review/feedback artifacts:

- `design_ledger.json`: hypothesis → variables → controls → sample → steps →
  decision → risks;
- `feedback_loop.json`: parameters, targets, constraints, row-level measurement
  validation and next action;
- `revision_log.json`, `revision.md`: reasoned evidence, exact diffs, plan and
  conclusion-scope impact;
- `preflight.json`, `preflight.md`: structural errors, open execution
  confirmations and simulation evidence. A narrative pass never hides them.

New v1.3 traceability and register artifacts:

- `candidate_provenance.csv`: one row per candidate parameter (12 parameters ×
  3 versions) with value, unit, basis/formula, source locator, status and
  independent re-check;
- `risks_and_alternatives.json`, `alternatives.csv`: risk register paired with
  alternative paths, stop/trigger, fallback version and plan-level fallbacks,
  separate from the raw `risks.csv`/`stopping_rules.json`;
- `exceptions_and_uncertainties.json`, `exceptions.csv`, `uncertainties.csv`,
  `missing_inputs.csv`: separate machine-readable registers for structural/input
  exceptions, open uncertainties/confirmations and absent inputs;
- `contract_compliance.checks[]` in `result.json`: per-field `output_contract`
  self-check with expected type, mapped payload path, status, null/type/enum
  details;
- `candidate_plans/V*.md`: each version now carries a parameter-provenance
  table, risk/alternative table, plan fallback note and the three registers.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, method, limits |
| `scripts/run.py` | protocol engine |
| `scripts/design.py` | ledger, feedback, revision, provenance, register, graph and preflight logic |
| `scripts/validate.py` | independent arithmetic/DAG/provenance/register/preflight checks |
| `scripts/selftest.py` | 76-check synthetic positive and negative end-to-end suite |
| `scripts/finalist_regression.py` | 55 focused numerical, contract, provenance and boundary checks |
| `scripts/opentrons_simulate.py` | optional offline simulation evidence adapter |
| `scripts/common.py` | shared utilities and contract self-check |
| `references/method.md` | formulas, DAG, feedback, revision and simulation rules |
| `references/output-contract.md` | artifact schema and status semantics |
| `references/failure-modes.md` | failure handling |
| `examples/reproduce.py` | one-command synthetic example run and invariant check |
| `examples/` | synthetic case, expected result and reproduction script, not formal test answers |

## Boundary

Planning only. The Skill does not execute, book, order, approve ethics/safety or
claim a vendor quote, measurement, optimizer recommendation or simulation pass.
Missing catalogue/price/approval/domain/evidence stays missing. A generic step
template must be replaced with the lab SOP. `execution_ready` is always false;
external human authorization is outside this Skill.
