# Failure modes — reproducible multistep analysis

| Failure | Detection | Response | Never done |
|---|---|---|---|
| Case file missing/unreadable | `load_case` | exit 2; `result.json` with `status: error`, uncertainty | silently continue |
| No table | ingest discovery empty | node `failed`; `status: empty`; `missing: missing_table` | invent a table |
| Unreadable file | reader notes / empty columns | file skipped; noted in `reader_notes`/`sources` | skip silently |
| No numeric outcome | `choose_columns` | analyse skipped; `missing: missing_column`; no test | pick a random column |
| No explicit plan | `choose_columns` | CLI override → task text cues → name/structure heuristics; source recorded in `selection` | guess from domain labels |
| Task text names no column | `task_plan_from_text` returns nulls | falls through to deterministic heuristics; limit line states the sources | invent a column mention |
| Numeric-coded group (`class` = 1/2/3) | `integer_coded` + group-like name | treated as group (`heuristic_integer_code`) | ignore it and pick a random outcome |
| No group column, other numeric features | `analyse` | exploratory Spearman screen (top 5 claims) + scatter of strongest; no between-group claim | call a correlation a group difference |
| Header-less numeric export | `looks_like_data_row` | first row kept as data, columns `col_1..col_n` | lose the first record as a header |
| Several data files | explicit case files preferred; else largest table | selection rule and `candidate_tables` recorded | blend unrelated tables |
| n<2 per group | complete cases | test skipped; descriptives only | test with n=1 |
| scipy missing | ImportError | analyse `blocked`; `missing: missing_capability`; no p | fabricate p |
| matplotlib missing | ImportError | visualise `blocked`; spec written; `missing: missing_capability` | attach a placeholder image |
| Render exception | try/except | visualise `blocked` with `error`; claim withheld; `uncertainty` | claim a figure |
| Claim locator missing | `verify_claims` / `audit.verify_claim` | claim `unsupported`; withheld; listed in missing/anomalies | reword to sound supported |
| Claim value mismatch | numeric compare 1e-9 relative | `unsupported`; list | keep the nicer number |
| Token mismatch | `fmt_num(value, sig) != token` | `unsupported`; audit error | print a rounded number no check backs |
| Number in claim text without a check | `NUM_TOKEN_RE` after stripping backticks | `uncited_number`; audit error | leave an untraceable number |
| Primary value/source/locator differs from its check | `verify_claim` | `primary_value_mismatch`; audit error | keep two versions of the truth |
| Duplicate rows | exact tuple compare | remove and count; `__source_row` kept | silently drop |
| Missing values | `parse_cell` missing kinds | complete-case per analysis; counts by kind; `missing: missing_values` | impute |
| Missing `__source_row` | CSV re-read | audit error `cleaned_source_rows` | lose row lineage |
| Extreme value | modified z > 3.5 (MAD; IQR fallback) | flagged and retained; listed in `outliers` + `anomalies` + claim | delete or winsorise automatically |
| Header unit declared | `split_unit_from_name` | parsed into `unit_table`; claims carry the unit | convert values silently |
| Header unit missing | `unit_table.status = undeclared` | claim says raw column values; limit line | assume a unit |
| Claim unit differs from header unit | audit `units` | audit error `unit_claim`/`unit_check` | relabel the unit |
| `output_contract` field unmapped / null | `check_contract` | `contract_checklist` ok=false; `status: partial`; uncertainty | invent content |
| `output_contract` field wrong type | `check_contract` | same; note `expected X, got Y` | coerce silently |
| Contract empty field | `check_contract` `empty` flag | warning + uncertainty line | hide it |
| Contract checklist stale | audit recompute vs stored / file | `contract_checklist_stored` / `contract_checklist_file` error | trust the stored checklist |
| Node output hash mismatch | audit / validate re-hash | `node_output_sha` error; lineage_ok=false | ignore edited artifact |
| Node input missing | audit | `node_input_exists` error | skip lineage |
| DAG cycle | `dag_is_acyclic` | audit + validate error; refuse to accept result | execute in arbitrary order |
| Row count not conserved | reconciliation | `row_conservation` / `outcome_conservation` error | round to fit |
| Step/claim counters mismatch | reconciliation | `steps_*` / `claims_*` error | trust summary text |
| Figure missing while visualise completed | reconciliation | `figure_files` error | report a drawn figure |
| Uncited numeric report line | report scan | `report_numbers_cited` error | publish prose-only numbers |
| Seed changed | manifest | new run; determinism only within seed | reuse old claims |
| Audit fails during run | `audit_outputs` | `status: partial`; `uncertainty` records errors; `result.audit.ok=false` | ship marked ok |

## Stop conditions

The pipeline stops a branch when:

- the input table cannot be read (`status: empty`);
- the outcome column is absent;
- no group column or fewer than two groups with n>=2 (the association screen
  still runs when numeric features exist and scipy is present; otherwise the
  node is `skipped` with a reason);
- a required dependency (`scipy`, `matplotlib`) is absent;
- a claim cannot be resolved against its artifact;
- the design is ambiguous and a confirmatory claim would be required.

It does not stop the whole run for a missing optional dependency; it degrades
that node and continues with the report/spec. A partial result is acceptable; an
invented result is not.

## Validation failures

`audit.py` and `validate.py` exit 1 when:

- any `output_contract` field is missing, null or of the wrong type, or the
  stored checklist differs from a fresh check of `result.json`;
- the DAG has a cycle, duplicate node ids, an edge to an unknown node, a node
  status outside the allowed set, or a node input/output that is missing or
  whose SHA-256 differs from the stamped hash;
- a claim check does not resolve, does not match its value, has a token that is
  not the canonical formatting of the value, leaves a number in the claim text
  unbacked, disagrees with its primary value/source/locator, or a claim marked
  `supported` fails while one marked `unsupported` would pass;
- a claim/check unit differs from the header unit declared in
  `00_ingest.json.unit_table`;
- `counts` does not reconcile with `00_ingest.json`, `02_clean_summary.json`,
  `01_cleaned.csv` (rows, columns, unique non-empty `__source_row`),
  `03/04/05` intermediate files, `pipeline.json` node statuses or
  `run_manifest.json`;
- a supported claim is missing from `report.md`, has no `evidence` entry, or a
  `[Cxxx]` in `report.md` is unknown/unsupported, or a numeric report line is
  uncited;
- missing values, outlier flags, skipped/blocked steps or withheld claims are
  not listed in `missing` / `anomalies` / `uncertainty`;
- `visualise` is completed but `figure.svg`/`figure.png` are missing or the SVG
  has no editable `<text>`;
- `result.artifacts` path is missing or its SHA-256/bytes differ.
