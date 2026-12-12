# Failure modes — experiment feasibility review

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No plans | loader empty | `status: empty` | invent a plan |
| <3 plans | count | `partial`; review what exists | pad with a synthetic version |
| No contract | contract empty | every resource `unknown`; no feasible; `partial` | assume availability |
| Plan omits requirement | missing field | `unknown`, not satisfied | infer it is present |
| Contract row lacks status | status missing | `unknown` | default to available |
| Spec mismatch | normalized compare | `partial`; require compatibility check | ignore |
| Sample n > contract qty | qty compare | `missing`; critical blocker | reduce n silently |
| Capacity < required/day | capacity compare | `partial` | ignore throughput |
| Missing price | unit_price None | unknown cost; budget unknown | estimate a quote |
| Lead time > deadline | finish compare | major/critical blocker | ignore |
| Ethics not approved | status | critical blocker; not feasible | assume approved |
| Parameter outside range | range parse | critical fail | clamp to range |
| Score boundary | decision rule | explicit threshold; no rounding | call 79 "feasible" |
| Free-text parse miss | no structured field | `unknown`; disclose parser limits | claim completeness |
| All plans insufficient | ≥4 unknown | `insufficient_information`; provisional recommendation | assert feasibility |

## Escalation

- A critical blocker (missing equipment, sample shortfall, out-of-range parameter,
  no ethics approval, budget overrun) makes the plan `not_feasible` regardless of
  score.
- A contract with no rows cannot support a feasibility claim; return `partial`.
- If a plan's text is too sparse to parse, report the parsed fields and treat
  the rest as unknown; do not ask the model to "fill in" the plan.

## Validation failures

`validate.py` exits 1 when:

- a plan lacks one of the seven categories;
- score is outside 0–100;
- more than one plan is recommended;
- `finish_day ≠ start_day + duration_days`;
- `known_cost ≠ Σ line_total`;
- an `unknown` resource appears in a plan whose `equipment_materials` category
  is `pass`;
- a critical blocker exists but the decision is `feasible`;
- the prospective-contract disclaimer is missing;
- the contract changed.
