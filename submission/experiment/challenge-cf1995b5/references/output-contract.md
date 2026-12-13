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
12. facts, assumptions and items to confirm;
13. hypothesis-to-evidence ledger and measurement feedback;
14. revision evidence and conclusion scope;
15. structured preflight and automation simulation.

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
  "decision_rules": [...],
  "design_ledger": {...},
  "feedback_loop": {...},
  "revision": {...},
  "preflight": {...},
  "execution_ready": false,
  "blocking_confirmations": ["..."]
}
```

## `sample_size.json`

`method`, `alpha`, `power`, `tails`, `n_per_group`, `total_n`, `formula`,
`inputs`, `achieved_power`, `assumptions`, `sensitivity[]`, `status`
(`computed`, `input`, `assumption_grid`, `to_confirm`).

## `variables.csv`

`name, role, operational_definition, unit, measurement, range, levels, direction,
target, source, status`. Extra direction/target fields may be blank; no direction
or threshold is inferred from a variable label.

## `controls.csv`

`type, purpose, excludes, n, source`.

## `materials.csv`

`item, spec, supplier, catalog, qty, qty_per_sample, unit, unit_price, currency,
lead_time_days, source`. Missing catalogue/price is blank, never a guessed value.

## `equipment.csv`

`item, model, spec, qty, day_rate, days, lead_time_days, source`.

## `steps.csv` / `timeline.json`

`id, phase, action, equipment, materials, parameters, duration_min, wait_days,
depends_on, per_sample, output, qc, acceptance, automation, start_day, finish_day,
critical`. Structured parameter dictionaries and automation specifications are
JSON-encoded in CSV.

`timeline.json` adds `duration_days`, `critical_path`, `acyclic`, `cycles`,
`duplicate_ids`, `missing_dependencies`, `schedulable` and a timing note. Cyclic
graphs have no critical path or claimed duration.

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

## `design_ledger.json`

`schema_version`, `chain`, `complete` and `rows[]`. Every row contains hypothesis
(and null statements), independent/dependent/confounder names, controls and their
purposes, n/group/total/status, procedure/measurement/analysis step IDs, a full
decision rule, risk triggers/stop rules, `trace_status` and `missing_links`.

## `feedback_loop.json`

`parameters[]`, `targets[]`, `constraints[]`, `decision_rule_ids[]`, `loop[]`,
`records[]`, accepted/rejected indices and counts, `state`, `next_action`,
`recommendation.status=not_generated` and accepted input formats. Each record
contains raw/extracted values, source pointer, schema/missing/unit/domain/QC
checks and `accepted_for_update`. No implicit model or optimized recommendation
is claimed.

## `effective_case.json`, `revision_log.json`, `revision.md`

The effective case is the exact regenerated input. Revision fields include stage,
canonical original/effective/override hashes, `changes[]` with JSON pointer,
operation and before/after, reason, evidence and completeness, conclusion-scope
class/impact, and before/after plan signatures. `result.change_records` repeats
each changed pointer with the same reason/evidence/scope.

## `preflight.json`, `preflight.md`

`status` (`pass|pass_with_confirmations|fail`), `ok`, error/open-confirmation
counts, blocker IDs, checks (`id`, `ok`, `severity`, `blocking_execution`,
`message`, `locator`), automation/simulation status and `execution_ready=false`.
Structural errors fail independent validation; warnings remain explicit open
execution confirmations. Simulation evidence includes protocol/runlog paths and
hashes when available; `hardware_execution` is always false in the adapter.

## Status semantics

- `ok`: protocol has variables, controls, steps, sample size (computed or fixed)
  and safety fields; remaining confirmations are disclosed.
- `partial`: generic step template, sensitivity grid instead of a single n,
  missing materials/hazards/budget, incomplete revision evidence, or structural
  preflight failure.
- `empty`: no objective.
- `error`: unreadable case.

`execution_ready` is always `false`; it becomes a real gate only after a human
closes the blocking confirmations.
