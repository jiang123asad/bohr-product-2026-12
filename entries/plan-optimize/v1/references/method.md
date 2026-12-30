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
planning aid. It never picks one cell and presents it as the answer. Supplied
alpha/power/tails, effect sizes, proportions and population sizes must be finite
numeric scalars in their mathematical domains. Embedded units, booleans, NaN/Inf,
incomplete method pairs and competing complete methods produce `input_error`;
they do not silently activate planning defaults. `relative_effect_unit` explicitly
distinguishes fraction from percent.

Achieved power for a computed n:

```
power = Φ(sqrt(n/2)*Δ/σ - z_{1-α/2}) + Φ(-sqrt(n/2)*Δ/σ - z_{1-α/2})
```

## 5. Materials, equipment and cost

- Only supplied catalogue numbers/prices are written.
- Missing catalogue → `null`; missing price → `null`.
- Cost = fixed material cost + per-sample material cost × total n + equipment
  quantity × day rate × booking days, only for fully supplied numeric inputs.
- Missing quantity/price, invalid numeric input or mixed explicit currencies makes
  `cost_known=null` and `cost_status=partial_unknown_resource_inputs`; the known
  subtotal and issues remain separate. Unavailable resources are not feasible.

## 6. Steps, DAG and timing

Steps have `id`, `depends_on`, `duration_min`, `wait_days`, `per_sample`.
Explicit `s/min/h/d` values are converted without stripping units; bare `duration`
uses minutes and `wait_days` uses calendar days. `workday_hours` defaults to 8 only
as a disclosed planning convention.

```
effective_min = duration_min × total_n    if per_sample, else duration_min
start = max(finish[pred])                 for all predecessors
finish = start + effective_min/(60×workday_hours) + wait_days
duration = max(finish)
critical path = backtrack from latest finish, then reverse into execution order
```

A cycle, unknown dependency, negative/invalid time or unresolved per-sample total n
prevents a claimed schedule. Durations are only from the input; a generic template
marks them as planning assumptions. Multi-batch and shared-resource calendars are
not established by this earliest-start dependency calculation.

## 7. Parameters and stopping

The allowed range for each independent variable comes from `levels`/`range`.
Out-of-range action defaults to "stop; do not extrapolate". Risks have likelihood/
impact, detection, mitigation, stop rule and alternative path; missing assessments
remain confirmations. The stopping-rules artifact maps trigger → action and
adds a human-escalation condition for safety/approval events.

## 8. Safety and ethics

- hazards: name, SDS, PPE, waste, first aid;
- human/animal involvement inferred conservatively from case text unless explicitly
  declared by Boolean fields; other ethics-required scopes are honoured;
- approval status/ID/consent;
- missing SDS or approval is a `to_confirm` blocking item.

The protocol is **never** execution-ready while these are open.

## 9. Three candidate versions

| Version | Design choice | Purpose |
|---|---|---|
| V1 | screening, declared primary arms, base n/group/batch, 1 batch | minimum replication |
| V2 | confirmatory, declared primary arms, base n/group/batch, 2 independent batches | fallback balance |
| V3 | high-information, declared primary arms, 1.5× n/group/batch, 3 independent batches | highest information |

Each version reports n/group/batch, total n, batches, power and its basis, dependency
schedule, known subtotal/total cost, currencies, resource/deadline status and a
deterministic planning heuristic. Recommendation requires known in-budget cost,
target power and no declared resource/deadline conflict. Otherwise V2 is labelled
a fallback with unresolved affordability, power, availability or timing; unknown
is never treated as affordable or feasible.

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

For each row, the Skill checks declared parameter/target presence, finite numeric
or declared categorical values, explicit unit compatibility, finite levels/ranges
and QC. Only an executed row with explicit `qc_pass=true` is accepted; pending,
planned, failed and unconfirmed rows are quarantined with their actual JSON-pointer
provenance. Unreadable or absent domains are not treated as satisfied. Constraint expressions are preserved for a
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
- a statement preventing inference beyond revised domains and accepted evidence;
- accepted-measurement/evidence links and per-review-request responses with changed
  paths or a reasoned no-change disposition.

`effective_case.json` allows independent recomputation of every diff and hash.
Every change also enters `result.change_records`. Changed inputs require reason,
evidence and explicit conclusion scope; measurement and reviewer feedback must
also be completely dispositioned. Invalid override JSON returns an honest error
instead of being silently ignored.

## 15. Structured preflight and offline Opentrons simulation

`preflight.json` separates **structural errors** (duplicate IDs, missing
dependencies, cycles, rejected measurement rows, failed simulation) from **open
execution confirmations** (undefined variables/domains, unconfirmed controls,
missing step parameters/durations, safety/ethics gaps or absent simulation).
`ok` means no structural error; it never means approved or executable. The
critical path is suppressed for cyclic graphs, and unknown dependencies are not
silently deleted. Declared zero durations remain zero; missing/invalid durations
or unresolved per-sample workload leave the schedule unresolved rather than
creating a lower-bound claim.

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

## 16. Provenance, separated registers and contract self-check

`candidate_provenance.csv` is a lookup layer over the deterministic candidate
calculation. For each V1/V2/V3 it records twelve parameters with value, unit,
basis/formula, source locator, status and re-check. `total_n` states
`n_per_group * arms * batches`; `power` cites the sample-size method and inputs;
`duration_days` cites the dependency DAG and flags batch/calendar lower bounds;
cost rows cite `materials.csv`/`equipment.csv` and keep partial totals unknown;
recommendation rows cite the constraint filter. `validate.py` re-computes
`total_n` and requires every candidate to carry all twelve rows.

`risks_and_alternatives.json`/`alternatives.csv` pair each risk with its
detection trigger, stop rule, alternative path, fallback version and status, and
list plan-level fallbacks from the recommended version. Alternatives are
planning options, not executed switches. The original `risks.csv` and
`stopping_rules.json` remain unchanged.

`exceptions_and_uncertainties.json` keeps three registers apart:
`exceptions[]` (structural preflight errors, sample-size input errors, rejected
measurements, incomplete revision evidence/feedback response, simulation errors,
contract mapping/type/enum failures), `uncertainties[]` (open execution
confirmations, `to_confirm` items, sensitivity grid, template procedure,
partial cost, duration lower bounds, fallback recommendations) and `missing[]`
(absent catalogue/price, effect size/SD, steps, budget, hazards, approval).
Matching CSVs mirror each list; counts and `execution_ready: false` are
cross-checked by the validator.

Each declared `output_contract` field is resolved through the known map,
normalized name, direct key or a dotted/slash nested path. The check row records
expected type, mapped payload path, presence, type/enum status and null status.
Null mapped values are disclosed, never invented; missing, wrong-type or
enum-mismatched fields become explicit exceptions and force `partial`.

## 17. Minimal synthetic reproduction

`examples/reproduce.py` runs `scripts/run.py` and `scripts/validate.py` on
`examples/mini_case.json`, writes the full artifact set and checks 13
observable invariants (sample size 63/126, three candidates with one
recommendation, partial cost, 17.12 working days, contract self-check,
36 provenance rows, separated risk/alternative and exception/uncertainty/missing
registers, `execution_ready: false`). It prints the exact commands and output
directory; it is an engineering fixture, not a formal case answer.
