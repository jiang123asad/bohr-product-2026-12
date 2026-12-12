# Output contract — experiment protocol

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`. Recognized contract keys
are aliased at the top level.

## `protocol.md`

Sections:

1. testable question and hypotheses;
2. variables and operational definitions;
3. controls;
4. sample size and sensitivity;
5. materials and equipment;
6. procedure and timing (critical path);
7. parameter ranges and stopping;
8. risks and stop/go;
9. safety and ethics;
10. data management;
11. versioned candidate plans;
12. facts, assumptions and items to confirm.

## `protocol.json`

```json
{
  "objective": "...",
  "hypotheses": ["..."],
  "variables": [...],
  "controls": [...],
  "sample_size": {...},
  "materials": [...],
  "equipment": [...],
  "steps": [...],
  "timeline": {"duration_days": 1.49, "critical_path": ["S01", "..."], "acyclic": true},
  "risks": [...],
  "safety": {...},
  "data_management": {...},
  "parameters": [...],
  "assumptions": [...],
  "candidates": [...],
  "recommended": "V2",
  "execution_ready": false,
  "blocking_confirmations": ["..."]
}
```

## `sample_size.json`

`method`, `alpha`, `power`, `tails`, `n_per_group`, `total_n`, `formula`,
`inputs`, `achieved_power`, `assumptions`, `sensitivity[]`, `status`
(`computed`, `input`, `assumption_grid`, `to_confirm`).

## `variables.csv`

`name, role, operational_definition, unit, measurement, range, levels, status`.

## `controls.csv`

`type, purpose, excludes, n, source`.

## `materials.csv`

`item, spec, supplier, catalog, qty, qty_per_sample, unit, unit_price, currency,
lead_time_days, source`. Missing catalogue/price is blank, never a guessed value.

## `equipment.csv`

`item, model, spec, qty, day_rate, days, lead_time_days, source`.

## `steps.csv` / `timeline.json`

`id, phase, action, equipment, materials, parameters, duration_min, wait_days,
depends_on, per_sample, output, qc, start_day, finish_day, critical`.

`timeline.json` adds `duration_days`, `critical_path`, `acyclic`.

## `risks.csv` / `stopping_rules.json`

`failure_mode, likelihood, impact, detection, mitigation, stop_rule, source`.
`stopping_rules.json` maps `trigger` → `action` and a human-escalation condition.

## `safety.json`

`hazards[]` (`hazard`, `sds`, `ppe`, `waste`, `first_aid`), `hazard_count`,
`sds_missing`, `human_material_involved`, `animal_involved`, `approval_status`,
`approval_id`, `consent`, `to_confirm`.

## `assumptions.csv`

`item, kind` (`fact|assumption|to_confirm`), `value`, `source`, `impact`.

## `candidates.csv`

`version, label, n_per_group, arms, batches, total_n, levels, power,
duration_days, cost_known, cost_status, unknown_cost_items, within_budget,
information_score, recommended`.

## Status semantics

- `ok`: protocol has variables, controls, steps, sample size (computed or fixed)
  and safety fields; remaining confirmations are disclosed.
- `partial`: generic step template, sensitivity grid instead of a single n,
  missing materials/hazards, or missing budget.
- `empty`: no objective.
- `error`: unreadable case.

`execution_ready` is always `false`; it becomes a real gate only after a human
closes the blocking confirmations.
