# Failure modes — experiment protocol

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No objective | both case/task empty | `status: empty` | invent a research goal |
| No hypothesis | no hypothesis field | `to_confirm` template; no direction claim | invent H1 |
| No effect size/SD | sample-size inputs incomplete | 3×3 sensitivity grid; `partial` | choose one n |
| No steps | no procedure | generic phase template, labelled | claim SOP compliance |
| Missing catalogue | material field absent | `null` + `to_confirm` | invent SKU/vendor |
| Missing price | unit price absent | `null`, cost partial | estimate a market price |
| No budget | budget absent | affordability unknown | assume affordable |
| No hazard/SDS | safety input empty | safety review incomplete; `partial` | assume non-hazardous |
| Human/animal material | text/fields | ethics approval blocking; never assume | claim approval |
| DAG cycle | topological sort fails | report; no critical path | invent an order |
| No durations | step fields absent | timeline not schedulable | invent durations |
| Unit mismatch | material units differ | keep original, `to_confirm` | convert silently |
| Out-of-range parameter | value outside domain | stop rule; no extrapolation | clamp to look feasible |
| Candidate over budget | cost > budget | mark `within_budget=false`; recommend lower version | hide overrun |
| Candidate power below target | computed power | mark; do not call it confirmatory | round power up |

## Escalation

- Any `to_confirm` in safety/ethics blocks execution; the report must say so.
- Any missing price blocks a total budget; the known subtotal is still reported.
- A generic step template must be replaced before the protocol is called
  executable.
- A DAG cycle is a design error; return `partial` and list the edge.

## Validation failures

`validate.py` exits 1 when:

- n does not match the formula from `sample_size.inputs`;
- a grid row does not match its formula;
- a dependency id is unknown or the graph has a cycle;
- `duration_days` is not the max finish day;
- there are not exactly 3 candidate versions or not exactly 1 recommended;
- a candidate total is not `n_per_group × arms × batches`;
- a material has an invented-looking catalogue/price with no source;
- `execution_ready` is true;
- the contract changed.
