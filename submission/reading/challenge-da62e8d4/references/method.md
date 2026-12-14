# Method: execution, comparison and attribution

## 1. Candidate resolution

Priority:

1. `case.candidates` / `implementations` / `methods` (list or dict);
2. auto-discovery of `.py`, `.R`, `.jl`, `.ipynb` under `/input`, excluding the
   Skill's own `run.py`, `validate.py`, `selftest.py`, `setup.py`, `conftest.py`.

Each candidate gets an id (`id`/`candidate_id`/`name`, else file stem). A
candidate can be:

- a path to an existing file (relative to `/input`);
- inline `code` materialized under `/app/work`;
- a command with placeholders.

Missing path/code -> `not_attempted`; no run is fabricated.

## 2. Execution contract

```python
subprocess.run(cmd, cwd=run_dir, env=env, capture_output=True,
               text=True, timeout=timeout)
```

- `cmd` is a list; no shell.
- `cwd` is a freshly recreated `run-NN-<id>/` under `/app/work`, so reused work
  directories cannot contribute stale JSON/CSV metrics.
- `PYTHONPATH` = `/input` + run dir + existing `PYTHONPATH`.
- `PYTHONHASHSEED=0`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1`.
- Candidate `env` entries override; selected effective values and timeout are recorded.
- Default timeout 120 s; case `timeout` or `--timeout` overrides.

Recorded per candidate: command, path, status, exit code, duration, timeout,
stdout (last 12 KB), stderr (last 12 KB), metrics, parameters, error.

Status vocabulary:

| Status | Meaning |
|---|---|
| `ran` | exit 0 and at least one metric parsed |
| `ran_no_metrics` | exit 0 but no metric parsed |
| `failed` | non-zero exit or executable/file error |
| `timeout` | timeout |
| `not_attempted` | no path/command/code |

## 3. Metric parsing

1. **stdout**: lines with `key=value` or `key: value`; key normalized to
   lowercase, spaces -> underscores; max key length 60.
2. **JSON**: every `*.json` under the run dir, recursively flattened with dot
   prefixes; numeric leaves only.
3. **CSV**: every `*.csv`, with `metric`/`name`/`key` and
   `value`/`result`/`reproduced` columns.

First occurrence wins (stdout before JSON before CSV; `setdefault` inside each
source). Non-finite values are ignored. A metric is matched by exact normalized
name or a unique dotted/underscored suffix; ambiguous suffixes return
`not_reported`. Arbitrary substring matching is not used because it can silently
select `train_rmse` when the reference intends `test_rmse` (or vice versa).

If a candidate writes decimals with units (`0.35 ms`), only the number is kept;
the unit must be declared in the reference if it matters.

## 4. Reference values

Sources:

1. `case.reference_values` / `references` / `paper_values` (list or dict);
2. `*.csv` rows with metric/value columns; optional tolerance, tolerance_type,
   unit and provenance columns are preserved;
3. text patterns `RMSE|MAE|MSE|accuracy|R2|AUC|F1|error|loss` followed by a
   number in `.txt/.md` (task.md excluded).

Every reference gets:

- `value` as float;
- `tolerance` (default `case.default_tolerance` or 0.05);
- `tolerance_type` (`relative` default, `absolute`, or `percent`; aliases `rel`,
  `abs`, `percentage`, `%` are normalized);
- optional `unit`, `source`, `page`, `paragraph_id`, `quote`.

A per-candidate `reference` overrides matching global metrics for that candidate;
all nonmatching global references remain in its comparison set. A single
`{"metric": ..., "value": ...}` object and keyed mappings are both accepted.
Effective candidate-scoped values are included in the result's reference catalog
even when no global reference list exists.

**Pre-declared:** tolerance must exist before the run; the Skill never widens it
after seeing a deviation.

## 5. Comparison

```
abs_error = |observed - reference|
rel_error = abs_error / |reference|       (reference != 0)
          = null                          (reference == 0; undefined)
limit     = tolerance * |reference|       (relative)
          = tolerance * |reference| / 100 (percent)
          = tolerance                     (absolute)
status    = pass if abs_error <= limit else fail
          = not_reported if observed is None
```

`comparison` is one object per candidate x reference. A metric absent from the
candidate is `not_reported`, never zero. The computed `limit`, tolerance type and
`within_tolerance` are explicit. Metrics recovered after a non-zero exit/timeout
remain in the diagnostic run log but are compared as `not_reported`, so a crashed
process cannot be classified as reproduced. At a zero reference, a relative or
percentage tolerance has limit zero: only an exact observation passes, and the
undefined relative error is reported as `null` with
`relative_error_defined=false`, rather than using an arbitrary epsilon denominator.

## 6. Attribution

| Code | Trigger | Confidence |
|---|---|---|
| `missing_dependency` | stderr contains ModuleNotFoundError/ImportError/No module named | 0.9 |
| `timeout` | timeout status | 0.95 |
| `missing_file_or_command` | "not found"/"No such file" in stderr | 0.85 |
| `runtime_error` | other non-zero exit | 0.7 |
| `metric_not_reported` | exit 0 but metric absent | 0.8 |
| `deviation_beyond_tolerance` | comparison fail | 0.75 |
| `implementation_or_parameter_difference` | another candidate reports a different value for the same metric | 0.55 |
| `shared_deviation_from_reference` | candidates agree with each other but not the reference | 0.5 |

Attribution is a ranked hypothesis. A parameter difference is not proven causal
without a controlled run that changes only that parameter.

## 7. Environment snapshot

Fields: Python version/executable, platform, machine, processor, CPU count,
cwd, relevant env vars, package versions from `importlib.metadata` (no package
import side effects).

The snapshot is not a container image. Exact reproduction can still fail due to
OS, BLAS, CUDA/driver, CPU instruction sets, or missing lockfiles. Those gaps are
recorded as limitations, not silently assumed.

## 8. Classification

```
no candidates            -> not_attempted
no references            -> not_attempted
all comparisons pass     -> reproduced
some pass, some not      -> partially_reproduced
ran, no pass             -> not_reproduced
nothing ran              -> not_attempted
```

`status: ok` only for `reproduced`. A failed check is a finding; the Skill does
not edit the target to force a pass.

## 9. Boundary cases

- **Two candidates, one deviates:** partially reproduced; the deviating one gets
  deviation + cross-candidate attribution; the matching one has no attribution.
- **Both deviate identically:** shared deviation; suggests reference/data
  definition difference, not implementation difference.
- **Candidate prints a table not `key=value`:** metric not reported unless it
  also writes JSON/CSV or a parseable line.
- **Candidate requires CLI parameters:** supply an explicit command with
  placeholders/arguments; the default launcher does not guess flags.
- **Candidate imports from `/input`:** `PYTHONPATH` includes it.
- **Candidate writes to `/input`:** cwd is the run dir; relative writes stay
  isolated. Absolute writes are the candidate's responsibility.
- **No original repo/data:** missing is recorded; the organizer synthetic trial
  is not called the authors' code or a full benchmark reproduction.
- **Permission denied:** `failed`; no retry outside the sandbox.
