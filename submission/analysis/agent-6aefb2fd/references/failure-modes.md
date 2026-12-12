# Failure modes — reproducible multistep analysis

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No table | ingest discovery empty | node `failed`; `status: empty` | invent a table |
| Unreadable file | reader exception | manifest records it; `status: error` | skip silently |
| No numeric outcome | type detection | analyse skipped; descriptive inventory | pick a random column |
| No group column | group detection | analyse/test skipped; report says so | compare arbitrary subsets |
| n<2 per group | complete cases | test skipped; descriptives | test with n=1 |
| scipy missing | ImportError | test `missing_capability`; no p | fabricate p |
| matplotlib missing | ImportError | visualise skipped; spec written | attach a placeholder image |
| Claim locator missing | ledger verification | claim `unsupported`; remove sentence | reword to sound supported |
| Claim value mismatch | numeric compare | `unsupported`; list | keep the nicer number |
| Duplicate rows | exact compare | remove and count | silently drop |
| Missing values | nulls | complete-case per analysis; report n | impute |
| Seed changed | manifest | new run; determinism only within seed | reuse old claims |
| DAG cycle | edge validation | refuse to run; report cycle | execute in arbitrary order |
| Contract loss | input contract | copy verbatim; unknown keys null | invent fields |
| Figure spec without figure | matplotlib missing | spec + report statement | claim a rendered figure |

## Stop conditions

The pipeline stops a branch when:

- the input table cannot be parsed;
- the outcome column is absent;
- a required dependency (`scipy`, `matplotlib`) is absent;
- a claim cannot be resolved;
- the design is ambiguous and a confirmatory claim would be required.

It does not stop the whole run for a missing optional dependency; it degrades
that node and continues with the report/spec.

## Validation failures

`validate.py` exits 1 when:

- the DAG has a cycle or an edge to an unknown node;
- a node output listed in `pipeline.json` does not exist;
- a `[Cxxx]` in `report.md` is missing from the ledger or is unsupported;
- a supported claim's locator does not resolve to the stated value;
- the cleaned CSV lost rows without a duplicate/drop record;
- the contract changed.
