# Method — experiment protocol generation and refinement

## 1. Objective and hypothesis

The objective is copied from the case/task, not paraphrased into a stronger
claim. A hypothesis is accepted only if it names a comparison, outcome,
direction and decision threshold. Otherwise it is written as a `to_confirm`
template and the protocol cannot become execution-ready.

## 2. Variables

Each variable:

- `role`: independent / dependent / confounder;
- `operational_definition`: how it is set or measured;
- `unit`;
- `measurement`: instrument/assay;
- `range` or `levels`;
- `status`: `defined` or `to_confirm`.

No variable is invented from a label; missing definitions stay `TO CONFIRM`.

## 3. Controls

| Type | What it excludes |
|---|---|
| negative/vehicle | vehicle, handling, time |
| positive/reference | assay insensitivity / null ambiguity |
| randomisation | allocation/selection bias |
| blocking | batch/time confounding |
| blinding | measurement/reporting bias |

A control with no n is a design recommendation, not a completed sample-size
calculation; the n is filled only when arms and total n are known.

## 4. Sample size

For a two-group mean difference:

```
n/group = 2 * (z_{1-α/2} + z_{power})² * σ² / Δ²
```

Finite population correction:

```
n_adj = n / (1 + (n-1)/N)
```

Two proportions:

```
n = [z_{1-α/2}*sqrt(2*pbar*(1-pbar)) + z_power*sqrt(p1(1-p1)+p2(1-p2))]²
    / (p1-p2)²
```

Standardised (CV + relative effect):

```
n/group = 2*(z... )² / (relative_effect / CV)²
```

If none of `Δ/σ`, `p1/p2`, `CV/relative effect` is supplied, the Skill emits a
3×3 grid (CV 0.1/0.2/0.3; relative effect 20/30/50%) and explicitly labels it a
planning aid. It never picks one cell and presents it as the answer.

Achieved power for a computed n:

```
power = Φ(sqrt(n/2)*Δ/σ - z_{1-α/2}) + Φ(-sqrt(n/2)*Δ/σ - z_{1-α/2})
```

## 5. Materials, equipment and cost

- Only supplied catalogue numbers/prices are written.
- Missing catalogue → `null`; missing price → `null`.
- Cost = fixed material cost + per-sample material cost × total n + equipment
  day rate × days, only for known prices.
- If any required price is missing, `cost_known` is `null` and
  `cost_status=partial_unknown_prices`; known line items are still listed.

## 6. Steps, DAG and timing

Steps have `id`, `depends_on`, `duration_min`, `wait_days`, `per_sample`.

```
start = max(finish[pred])          for all predecessors
finish = start + duration/60/8 + wait_days
duration = max(finish)
critical path = backtrack from the latest finish through the latest predecessor
```

A cycle is detected before timing; the Skill refuses to report a critical path
for a cyclic graph. Durations are only from the input; a generic template marks
them as planning assumptions.

## 7. Parameters and stopping

The allowed range for each independent variable comes from `levels`/`range`.
Out-of-range action defaults to "stop; do not extrapolate". Risks have detection,
mitigation and a stop rule; the stopping-rules artifact maps trigger → action and
adds a human-escalation condition for safety/approval events.

## 8. Safety and ethics

- hazards: name, SDS, PPE, waste, first aid;
- human/animal involvement inferred from the case text;
- approval status/ID/consent;
- missing SDS or approval is a `to_confirm` blocking item.

The protocol is **never** execution-ready while these are open.

## 9. Three candidate versions

| Version | Design choice | Purpose |
|---|---|---|
| V1 | screening, fewer levels/batches, base n | minimum viable |
| V2 | confirmatory, all levels, 2 batches, base n | recommended balance |
| V3 | high-information, all levels + intermediate, 1.5× n, 3 batches | highest information |

Each version reports n/group, total n, batches, power, duration, known cost,
unknown price items, budget status and information score. The recommendation is
the highest-information version with `within_budget=true` and target power. If
no version has a fully known in-budget cost (missing price), the Skill defaults
to the confirmatory V2 and discloses the unknown cost; it never treats unknown
cost as affordable.

## 10. Facts vs assumptions

Every row has:

- `kind`: `fact`, `assumption`, `to_confirm`;
- `value`;
- `source` (`input:...`, `computed...`, `generated`);
- `impact` if wrong.

`execution_ready` is `false`; `blocking_confirmations` lists the open items.

## 11. Determinism

No random seed. Candidate versions are deterministic functions of the inputs.
The same case produces the same n, timeline and candidate table. Timestamps and
absolute source paths are provenance, not scientific outputs.

## 12. Hypothesis-to-evidence ledger and decision rules

`design_ledger.json` preserves this chain for every primary hypothesis:

```
hypothesis → independent/dependent/confounder variables → controls
→ n/group and total n → procedure/measurement/analysis steps
→ primary contrast + statistical/effect/QC gates → failure triggers/stop rules
```

Missing links are listed instead of being filled by a generic narrative. A
non-significant primary test is not evidence of equivalence. Failed blank,
positive or other QC controls invalidate the affected run; they do not support a
null biological conclusion. Alpha defaults used for planning are labelled, and
multiplicity/model/acceptance limits remain confirmations when not supplied.

## 13. Parameter/target/constraint measurement feedback

The feedback schema follows the useful separation in
[BayBE](https://github.com/emdgroup/baybe): independent **parameters** have
finite domains, measured **targets** have units and operational definitions, and
**constraints** remain explicit. BayBE's documented loop recommends parameter
configurations, accepts target measurements with `add_measurements`, and then
refines recommendations; this Skill adopts the auditable measurement boundary,
not an implicit Bayesian model.

Source: [BayBE README, Quick Start and Optimization Loop](https://github.com/emdgroup/baybe#quick-start)
and [BayBE documentation](https://emdgroup.github.io/baybe/) (accessed 2026-12-13).

Accepted input records may be flat (parameter/target names as keys) or nested:

```json
{
  "parameters": {"dose": 10},
  "targets": {"response": 1.25},
  "units": {"dose": "µM", "response": "g/plant"},
  "qc_pass": true
}
```

For each row, the Skill checks declared parameter/target presence, explicit unit
compatibility, finite levels/ranges and QC. Rejected rows are quarantined with
`input:case.json#/measurements/<index>` provenance. Unreadable or absent domains
are not treated as satisfied. Constraint expressions are preserved for a
recommender/preflight check and are not claimed to be evaluated when they are
not. Accepted rows can be cited in a later finalize revision; no next optimized
configuration, surrogate fit or measured future response is generated implicitly.

## 14. Revision evidence and conclusion scope

`protocol_overrides.json` uses case-shaped fields plus an optional `_revision`
object with `reason`, `evidence[]` and `conclusion_scope`. Metadata is removed
before the deep merge and therefore never becomes a scientific input. Dictionaries
merge recursively; lists and scalar values replace their predecessors.

The revision log contains:

- SHA-256 of canonical original, effective and override JSON;
- deterministic JSON-pointer `added|removed|changed` records with before/after;
- reason and operator-supplied evidence (not independently verified);
- compact before/after arm/domain/response/n/timeline/budget/candidate signatures;
- `estimand_or_domain_changed`, `measurement_evidence_updated`,
  `resource_or_procedure_only` or `no_input_change` scope classification;
- a statement preventing inference beyond revised domains and accepted evidence.

`effective_case.json` allows independent recomputation of every diff and hash.
Every change also enters `result.change_records`. Changed inputs without both a
reason and evidence fail `validate.py`. Invalid override JSON returns an honest
error instead of being silently ignored.

## 15. Structured preflight and offline Opentrons simulation

`preflight.json` separates **structural errors** (duplicate IDs, missing
dependencies, cycles, rejected measurement rows, failed simulation) from **open
execution confirmations** (undefined variables/domains, unconfirmed controls,
missing step parameters/durations, safety/ethics gaps or absent simulation).
`ok` means no structural error; it never means approved or executable. The
critical path is suppressed for cyclic graphs, and unknown dependencies are not
silently deleted. Declared zero durations remain zero; missing durations yield
only a disclosed lower-bound timing calculation.

For automation, steps should specify API/robot requirements, labware and deck
slots, pipette/instrument and mounts, source/destination wells, transfer volumes,
mixing/repetitions, tip handling, and expected output/QC. These details come from
the supplied protocol; they are not guessed.

The optional adapter follows the
[Opentrons Python API tutorial](https://docs.opentrons.com/python-api/tutorial/)
and [Executing and Simulating reference](https://docs.opentrons.com/python-api/reference/execute-simulate/)
(accessed 2026-12-13). It calls `opentrons.simulate.simulate` on an explicit
protocol file and saves `format_runlog` output. The reference documents both
`opentrons_simulate` and `python -m opentrons.simulate`; this adapter provides an
equivalent file-based entry point with structured evidence. It returns nonzero
for missing protocol, unavailable dependency or simulation exception.

A verified pass requires `status=passed`, the current protocol file hash and the
runlog hash. Missing evidence or a hash mismatch cannot become a pass. Offline
simulation does not connect to hardware and does not establish calibration,
physical liquid behaviour, biological validity, safety or authorization.
