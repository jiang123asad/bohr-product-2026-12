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
The same case produces the same n, timeline and candidate table.
