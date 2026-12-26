# Output contract

`result.json` is UTF-8 JSON. Candidate order follows the case list (or discovery
order); comparison rows are grouped by candidate then reference order.

## Required top-level fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | case id |
| `challenge_id` | string | `challenge-da62e8d4` |
| `status` | `ok \| partial \| empty \| error` | outcome |
| `output_contract` | any | verbatim case contract or `null` |
| `summary` | string | candidates, metrics, pass/fail, classification |
| `artifacts` | list | `{path, kind, sha256, bytes, note}` |
| `evidence` | list | candidate/reference locators |
| `uncertainty` | list | environment, synthetic trial, no-pass limits |
| `missing` | list | missing code/repo/data/reference |
| `sources` | list | `{path, sha256, status, bytes, note}` |
| `change_records` | list | `{at, action, version}` |
| `validation` | object | validator report |
| `contract_compliance` | object | preserved/mapped/unmapped/null_keys |

## Reproduction fields

| Field | Type | Invariant |
|---|---|---|
| `reference_values` | list | effective global + unique candidate-scoped references; every item has metric + finite numeric value + tolerance |
| `reference_count` | int | equals `len(reference_values)` |
| `candidates` | list | one object per candidate |
| `candidate_count` | int | equals `len(candidates)` |
| `comparison` | list | one cell per candidate x reference |
| `environment` | object | python/platform/cwd/packages |
| `reproducibility` | object | classification/reason/all_pass/any_pass |
| `counts` | object | candidates/references/comparisons/pass/fail/not_reported |

## Candidate object

```json
{"candidate_id": "A", "command": ["python", "candidate_a.py"],
 "path": "/input/candidate_a.py", "status": "ran", "exit_code": 0,
 "duration_s": 0.12, "timeout_s": 120, "parameters": {"dt": 0.1},
 "stdout": "y_final=0.348678", "stderr": "",
 "metrics": {"y_final": 0.348678}, "error": null,
 "effective_env": {"PYTHONHASHSEED": "0", "OMP_NUM_THREADS": "1"},
 "comparison": [...], "attribution": [...], "note": "dt=0.1"}
```

| Field | Invariant |
|---|---|
| `candidate_id` | unique |
| `status` | ran / ran_no_metrics / failed / timeout / not_attempted |
| `exit_code` | int or null |
| `duration_s` | numeric or null |
| `command` | list or null |
| `metrics` | object of numeric values |
| `attribution` | list of `{code, detail, confidence}` |

## Reference value

```json
{"metric": "y_final", "value": 0.348678, "tolerance": 0.01,
 "tolerance_type": "absolute", "unit": null,
 "source": "paper.txt", "page": 1, "paragraph_id": "p1",
 "quote": "Reported y_final = 0.348678 ..."}
```

| Field | Invariant |
|---|---|
| `metric` | non-empty |
| `value` | numeric |
| `tolerance` | numeric >= 0 |
| `tolerance_type` | `relative`, `absolute`, or `percent` |
| `source`/`page`/`paragraph_id`/`quote` | optional locator |

## Comparison cell

```json
{"candidate_id": "A", "metric": "y_final", "reference": 0.348678,
 "observed": 0.348678, "observed_key": "y_final", "unit": null,
 "tolerance": 0.01, "tolerance_type": "absolute", "limit": 0.01,
 "abs_error": 0.0, "rel_error": 0.0, "within_tolerance": true,
 "status": "pass", "source": "paper.txt", "page": 1, "paragraph_id": "p1",
 "quote": "..."}
```

`status`: `pass`, `fail`, `not_reported`. `observed` is null only for
`not_reported`. A `pass` must have `abs_error <= limit`; pass/fail cells are only
valid for a candidate whose run status is `ran`. `limit` is the declared absolute
threshold after applying relative or percentage tolerance when applicable. At a
zero reference, `rel_error=null` and `relative_error_defined=false`; pass/fail
still uses the declared absolute limit (zero for relative/percentage tolerance).

## Reproducibility

```json
{"classification": "partially_reproduced",
 "reason": "At least one metric is within tolerance and at least one is not.",
 "all_pass": false, "any_pass": true,
 "tolerance_scope": "pre-declared per metric; no post-hoc tuning"}
```

| Classification | Meaning |
|---|---|
| `reproduced` | all supplied metrics pass |
| `partially_reproduced` | some pass, some fail/missing |
| `not_reproduced` | ran but none pass |
| `not_attempted` | no candidate or no reference |

`status: ok` iff classification `reproduced`.

## Environment

```json
{"python_version": "3.11.2", "python_executable": "...", "platform": "...",
 "machine": "AMD64", "processor": "...", "cwd": "/app/work", "cpu_count": 8,
 "env": {"PYTHONHASHSEED": "0", "OMP_NUM_THREADS": "1"},
 "packages": {"numpy": "2.2.6", "scipy": "1.16.0", "...": null}}
```

Package lookup uses metadata, not imports, so a broken optional package does not
crash the report.

## Contract aliases

`reproduction`/`reproducibility` -> `reproducibility`; `candidates`/`runs` ->
`candidates`; `comparison`/`results` -> `comparison`; `environment`;
`reference_values`/`references`; `attribution` -> `candidates`;
`parameters`/`parameter_alignment` -> `parameter_alignment`;
`checklist`/`reproduction_checklist` -> `reproduction_checklist`;
`result`; `uncertainties`.

Aliased keys are copied at top level, and any additional contractual keys receive
non-null semantic defaults recorded in `contract_compliance.synthesized_defaults`
(`unmapped: []`, `null_keys: []`).

## Validator invariants

1. Core fields, case id, status, contract echo, hashes.
2. Reference metric/value/tolerance/tolerance_type valid; numeric fields finite.
3. Candidate ids unique; run status vocabulary; attribution entries have codes.
4. Comparison candidates exist; status vocabulary; errors, relative errors and
   limits are recomputed from observed/reference/tolerance; pass/fail requires a
   successful run and `within_tolerance` must agree.
5. Counts and candidate/reference totals match.
6. Classification is consistent with pass/fail/not_reported:
   - reproduced => no fail/not_reported and at least one pass;
   - partially_reproduced => at least one pass and one non-pass;
   - not_reproduced => no pass and at least one fail/not_reported;
   - not_attempted => no pass.
7. `status: ok` only for `reproduced`; `reproduced` implies `status: ok`.
8. No candidates => `not_attempted`.
9. Environment has python_version/platform/cwd/packages.
10. Exit 1 on structural errors. The report is printed, optionally written to
    `--report`, and persisted in `result.json` under `validation`.
