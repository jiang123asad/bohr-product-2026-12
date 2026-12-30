# Failure modes — experiment feasibility review

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No plans | loader empty | `status: empty` | invent a plan |
| <3 plans | count | `partial`; review what exists | pad with a synthetic version |
| No contract | contract empty | every resource `unknown`; no feasible; `partial` | assume availability |
| Plan omits requirement | missing field | `unknown`, not satisfied | infer it is present |
| Contract row lacks status | status missing | `unknown` | default to available |
| Spec mismatch | normalized compare | `partial`; require compatibility check | ignore |
| Unit mismatch | unit conversion fails | `partial`; quantity not verified; gap | compare raw numbers |
| Quantity unit conversion | L vs mL etc. | convert; shortfall in contract unit | treat 2 L as 2 mL |
| Quantity shortfall | converted compare | `missing`; `shortfall_qty`; critical blocker | reduce requirement silently |
| Sample total | n × groups × replicates | compare with sample qty; shortfall → `missing` | use n alone when n is per group |
| Throughput | capacity_per_day | `days_needed = ceil(required/capacity)`; over plan → `partial` | ignore daily capacity |
| Price missing | unit_price None | unknown cost; budget `None`; uncertainty row | estimate a quote |
| Plan qty missing | qty None | `partial`; uncertainty row | assume 1 unit |
| Lead time > deadline | finish compare | major/critical blocker | ignore |
| Ethics not approved | status | critical blocker; not feasible/conditional | assume approved |
| No ethics trigger | explicit "no human/animal/hazard" | pass with no-trigger evidence | demand approval anyway |
| Parameter outside range | domain parse + unit conversion | fail; critical blocker | clamp to range |
| Incomplete risk mode | missing detection/mitigation/stop | `conditional`; per-risk gap/blocker | count name-only risk as covered |
| Critical risk unmitigated | derived/stated critical + no mitigation | risk `fail`; critical blocker | ignore severity |
| Unknown domain/unit | parameter incomplete | `conditional`/`unknown` | claim range compliance |
| Contract field wrong type/missing | `check_output_contract` | checklist `ok=false`; validate exits 1 | silently rename field |
| Score boundary | decision rule | explicit threshold; no rounding | call 79 "feasible" |
| Free-text parse miss | no structured field | `unknown`; disclose parser limits | claim completeness |
| All plans insufficient | ≥4 unknown | `insufficient_information`; provisional recommendation | assert feasibility |

## Escalation

- A critical blocker (missing equipment, sample/quantity shortfall, out-of-range
  parameter, no ethics approval, critical unmitigated risk, budget overrun) makes
  the plan `not_feasible` regardless of score.
- A contract with no rows cannot support a feasibility claim; return `partial`.
- If a plan's text is too sparse to parse, report the parsed fields and treat
  the rest as unknown; do not ask the model to "fill in" the plan.
- If the output contract cannot be satisfied by the actual result, report the
  failed fields in `contract_checklist.json`; do not fabricate a value just to
  satisfy a type.

## Validation failures

`validate.py` exits 1 when:

- a plan lacks one of the seven categories, its score is outside 0–100, or the
  stored score differs from the weighted recomputation;
- the decision does not match the rule (unknown count, conditional count,
  critical blockers, score thresholds);
- more than one plan is recommended;
- `finish_day ≠ start_day + duration_days`, or `start_day ≠ max(start_drivers)`;
- `known_cost ≠ Σ line_total`, or `within_budget` disagrees with known cost and
  unknown-price items;
- a quantity shortfall exists but status is not `missing`/`partial`, or a unit
  mismatch/missing resource is counted in an `equipment_materials` pass;
- the sample shortfall or converted quantity disagrees with the recorded
  quantities, or `days_needed` disagrees with ceil(required/capacity);
- an `unknown`/`partial` resource or a shortfall appears in a plan whose
  `equipment_materials` category is `pass`;
- `risk_anomaly=pass` with fewer than three handled risk rows (mitigation plus
  detection, stop rule or fallback), or a complete row lacks
  detection/mitigation/stop rule;
- `risk_anomaly=fail` without a critical unmitigated risk;
- parameter status disagrees with inside/outside/incomplete domain states;
- ethics passes while the approval is pending/denied or hazardous work lacks
  SDS/hazard handling;
- a blocker lacks severity/resolution/owner; a blocking gap lacks next_action;
- a CSV row count, `missing` list length or `uncertainty` list length disagrees
  with the corresponding result list;
- `contract_checklist.json` or `result.contract_selfcheck` disagrees with the
  independently recomputed field checklist, or any requested field fails;
- the prospective-contract disclaimer is missing, or the contract is changed;
- an artifact is missing or its hash differs.
