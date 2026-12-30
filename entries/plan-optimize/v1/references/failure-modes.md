# Failure modes — experiment protocol

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No objective | both case/task empty | `status: empty` | invent a research goal |
| No hypothesis | no hypothesis field | `to_confirm` template; no direction claim | invent H1 |
| No complete effect-size method | no complete Δ/σ, p1/p2 or CV/effect pair | 3×3 sensitivity grid; `partial` | choose one n |
| Invalid/incomplete numeric method | strict scalar/domain/method-pair checks | `input_error`; no n | silently use defaults |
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
| Measurement missing parameter/target | row-level schema check | reject row; preflight error | update from partial evidence |
| Measurement unit mismatch | explicit units differ | preserve units; reject row | silently convert or relabel |
| Measurement outside parameter domain | finite levels/range check | quarantine row; expert review | clamp or call it in-domain |
| Measurement QC failed/pending/unconfirmed | `qc_pass` is not true or failed/pending status | exclude from revision evidence | treat as a successful observation |
| No declared parameter/target schema | feedback schema check | reject measurement rows | accept unconstrained numbers |
| Revision lacks reason/evidence/scope or feedback response | `_revision` envelope + diff/link audit | mark incomplete; validator exits 1 | hide or silently apply the edit |
| Malformed override JSON | parse/object-root check | `status=error`, nonzero exit | silently use the baseline |
| Duplicate step IDs | graph diagnostic | preflight error; validator exits 1 | rename or overwrite a step |
| Automation simulation unavailable/missing | adapter/preflight evidence check | disclose confirmation; no execution | fabricate a simulation pass |
| Automation simulation failed/hash mismatch | nonzero adapter/status + hashes | preflight error or failed verification | run hardware or claim validation |
| Declared `output_contract` field unmapped/wrong type/enum | per-field `contract_compliance.checks[]` | record exception; `partial`; validator exits 1 | silently omit or coerce the field |
| Candidate parameter lacks basis/source/re-check | provenance completeness check | mark `to_confirm`; validator exits 1 if required row missing | publish a bare number without provenance |
| Missing catalogue/price/budget/hazard/approval | `missing_inputs.csv` + `uncertainties.csv` | list separately; keep `to_confirm` | merge missing with exceptions or fill silently |
| Risk without alternative path | `risks_and_alternatives.json` assessment | mark `partial`; alternative listed as `TO CONFIRM` | treat a stop rule as an alternative plan |

## Escalation

- Any `to_confirm` in safety/ethics blocks execution; the report must say so.
- Any missing price blocks a total budget; the known subtotal is still reported.
- A generic step template must be replaced before the protocol is called
  executable.
- A DAG cycle is a design error; return `partial` and list the cycle.
- Rejected measurement rows cannot be cited as accepted revision evidence.
- Every changed input needs a reason, evidence locator and conclusion-scope statement.
- Opentrons simulation is offline only; missing/failed evidence blocks execution,
  but even a verified pass does not authorize execution.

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
- a ledger references an unknown variable/step/decision or the wrong sample size;
- an incomplete, non-finite, unit-incompatible, out-of-domain or QC-failed/unconfirmed row was accepted;
- original/effective hashes or the independent revision diff do not match;
- a changed revision lacks reason/evidence/conclusion scope, feedback links or native change records;
- preflight counts/semantics are inconsistent or structural preflight fails;
- automation evidence status disagrees with independent hash verification;
- a candidate lacks required parameter provenance, a provenance total disagrees
  with n×arms×batches, or the provenance CSV disagrees with the JSON rows;
- risk/alternative counts or plan fallbacks are inconsistent, or CSV registers
  disagree with the structured exception/uncertainty/missing lists;
- preflight structural errors are not covered by the exception register;
- the contract changed, a declared field is unmapped, its delivered type/enum
  differs, or `contract_compliance.checks[]` disagrees with the delivered value.
