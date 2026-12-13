# experiment-protocol-builder

Turn an objective into a schedulable protocol with controls, sample-size
arithmetic, resources, timing, decision rules, risks, safety/ethics confirmations
and three versioned candidate plans. Version 1.1 adds hypothesis-to-evidence
traceability, validated measurement feedback, auditable revisions and structured
preflight with optional offline Opentrons simulation.

## Run

```bash
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work
# put corrected fields and a reasoned _revision envelope in /app/work/protocol_overrides.json
python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage finalize
python -B scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Python 3.10+; no third-party dependency is required for baseline generation or
validation. Use `python -B scripts/selftest.py` for the synthetic positive and
negative regression suite.

## Measurement-aware revision

`feedback_loop.json` distinguishes independent parameters, measured targets and
constraints. Supply one flat or nested record per executed configuration, with
all parameter/target values, optional explicit units and QC status. Incomplete,
unit-incompatible, out-of-domain and QC-failed rows are rejected. The Skill does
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
conclusion scope and the effective revised input. Missing revision reason or
evidence is an independent-validation error.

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

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, method, limits |
| `scripts/run.py` | protocol engine |
| `scripts/design.py` | ledger, feedback, revision, graph and preflight logic |
| `scripts/validate.py` | independent arithmetic/DAG/provenance/preflight checks |
| `scripts/selftest.py` | synthetic positive and negative end-to-end regressions |
| `scripts/opentrons_simulate.py` | optional offline simulation evidence adapter |
| `scripts/common.py` | shared utilities |
| `references/method.md` | formulas, DAG, feedback, revision and simulation rules |
| `references/output-contract.md` | artifact schema and status semantics |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic case and expected result, not formal test answers |

## Boundary

Planning only. The Skill does not execute, book, order, approve ethics/safety or
claim a vendor quote, measurement, optimizer recommendation or simulation pass.
Missing catalogue/price/approval/domain/evidence stays missing. A generic step
template must be replaced with the lab SOP. `execution_ready` is always false;
external human authorization is outside this Skill.
