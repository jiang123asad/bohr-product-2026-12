---
name: numerical-method-reproduction
description: >-
  Run candidate numerical methods against a paper's declared reference values,
  record the environment and parameters, compare within pre-declared tolerances,
  and attribute deviations. Use when a task asks to reproduce a method, verify a
  numerical result, align paper/repo parameters, or explain why results do not
  match. Triggers: 数值复现, 论文复现, 参数复原, 环境快照, 指标验算, 差异归因,
  reproduction, tolerance comparison, numerical validation.
---

# Numerical method reproduction

Executes each candidate implementation in an isolated directory with a timeout,
captures the exact command/environment/stdout/stderr, parses metrics, compares
them with paper reference values under pre-declared tolerances, and attributes
deviations. Missing code, data or repositories stay missing; the Skill never
simulates the original experiment.

## When to use

- A paper declares a numerical result and the task supplies candidate code.
- You must check whether reproduction is within a stated tolerance.
- You must explain a mismatch (environment, dependency, parameter, data,
  implementation, or reference definition).
- You need an auditable run log and environment snapshot.

Do not use for: reimplementing a method from scratch, proving a paper is wrong,
running untrusted code without a timeout, or claiming a full benchmark
reproduction when only a synthetic trial is supplied.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | usually | case id, `candidates`, `reference_values`, `tolerance`, `output_contract` |
| `/input/*.py`/`*.R`/`*.jl` | when no candidate list | candidate implementations |
| `/input/*.csv` | optional | reference metrics (`metric,value`) |
| `/input/*.txt`/`*.md` | optional | method description/parameters |
| `/app/work` | writable | isolated run directories |

Candidate schema:

```json
{"id": "A", "path": "candidate_a.py",
 "command": ["{python}", "{path}"],
 "parameters": {"dt": 0.1},
 "timeout": 60,
 "reference": {"y_final": 0.348678}}
```

- `path` may be relative to `/input`.
- `command` may be a list or string; placeholders `{python}`, `{path}`,
  `{work}`, `{input}` are substituted.
- No command -> Python/R/Julia launcher based on suffix.
- `code` can supply source text inline; it is materialized under `/app/work`.
- `reference` overrides matching global metrics for that candidate while retaining
  all other global references; list/dict/single-object entries retain `tolerance`,
  `tolerance_type` and provenance fields.
- `timeout`/`timeout_s` and `env` are candidate-specific; selected effective
  thread/hash variables are recorded without dumping arbitrary environment secrets.

Reference schema:

```json
{"metric": "y_final", "value": 0.348678,
 "tolerance": 0.01, "tolerance_type": "absolute",
 "source": "paper.pdf", "page": 3, "paragraph_id": "p003-b002",
 "quote": "y_final = 0.348678"}
```

`tolerance_type` is `relative` (default), `absolute`, or `percent`. Tolerance must be
declared before the run; the Skill does not tune it afterward.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | candidates, comparison, environment, classification, attribution, evidence |
| `reproduction-plan.json` | case id, sources, references, candidates, environment, comparison |
| `environment.json` | Python/platform/CPU/packages/env vars |
| `run-log.txt` | command, stdout, stderr, exit, duration per candidate |
| `comparison.csv` | candidate x metric: reference, observed, error, tolerance, status |
| `results.csv` | compact comparison |
| `attribution.md` | per-candidate attribution entries |
| `report.md` | full readable report |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill

python "$SKILL_DIR/scripts/run.py" --input /input --task /input/task.md \
  --out /app/output --work /app/work --timeout 120

python "$SKILL_DIR/scripts/validate.py" --input /input \
  --result /app/output/result.json --report /app/output/validation.json
```

One deterministic run per candidate. The Skill does not ask the agent to run
commands manually; every command is recorded.

## Method

### 1. Candidate discovery

1. `case.candidates` / `implementations` / `methods` (list or dict).
2. Otherwise auto-discover `.py`/`.R`/`.jl`/`.ipynb` under `/input`, excluding
   `run.py`, `validate.py`, `selftest.py`, `setup.py`, `conftest.py`.
3. Maximum 6 candidates; each gets its own `run-NN-<id>` directory.

A missing path/code -> candidate `not_attempted` with reason; no fake run.

### 2. Execution

- `subprocess.run` with a list of arguments, no shell.
- `cwd` = a freshly recreated isolated run directory; stale JSON/CSV metrics
  from an earlier invocation are removed before execution.
- `PYTHONPATH` includes `/input` and run dir.
- Timeout per candidate (default 120 s, case/CLI override).
- Environment: `PYTHONHASHSEED=0`, `OMP_NUM_THREADS=1`,
  `MKL_NUM_THREADS=1`, plus candidate-specific `env`.
- Capture exit code, duration, stdout (last 12 KB), stderr (last 12 KB).
- Non-zero exit -> `failed`; timeout -> `timeout`; executable missing ->
  `failed` with reason.

**Safety:** only candidate commands are executed; no shell metacharacter
interpretation; no network access is attempted by the Skill; arbitrary code is
still arbitrary, so run in a disposable environment when possible.

### 3. Metric parsing

Priority: stdout `key=value` / `key: value`, then JSON files under the run
directory (flattened), then CSV with `metric/name/key` + `value/result`.
Metric names are lowercased; dots/underscores are tolerated. First occurrence
wins, non-finite numbers are ignored, and matching is exact or a unique suffix:
ambiguous names such as `train_rmse` plus `test_rmse` are `not_reported`, never
selected by arbitrary substring order. A process that exits 0 with no metric ->
`ran_no_metrics`. Metrics printed by a failed/timed-out process remain diagnostic
but cannot produce a passing comparison.

### 4. Comparison

For each candidate x reference:

```
abs_error = |observed - reference|
relative_error = abs_error / |reference|  (nonzero reference; otherwise null)
limit = tolerance * |reference|          (relative)
      = tolerance * |reference| / 100    (percent)
      = tolerance                        (absolute)
status = pass if abs_error <= limit else fail
```

No reference value -> `not_reported`. Reference values are never changed to fit
the output.

### 5. Attribution

| Code | When |
|---|---|
| `missing_dependency` | stderr has `ModuleNotFoundError`/`ImportError`/`No module named` |
| `timeout` | process exceeded its timeout |
| `missing_file_or_command` | executable/data file not found |
| `runtime_error` | other non-zero exit |
| `metric_not_reported` | exit 0 but the reference metric is absent |
| `deviation_beyond_tolerance` | observed metric outside the pre-declared limit |
| `implementation_or_parameter_difference` | another candidate reports a different value for the same metric |
| `shared_deviation_from_reference` | candidates agree with each other but not the reference; check data/reference definition |

Attribution is a ranked hypothesis with confidence, not a proven cause. If the
original code/data/repository is absent, it is recorded as missing; no synthetic
data is substituted.

### 6. Environment snapshot

Records Python version/executable, platform, machine, processor, CPU count,
working directory, relevant env vars (`PYTHONHASHSEED`, thread limits,
`CUDA_VISIBLE_DEVICES`, `TZ`), and installed versions from package metadata for
numpy/scipy/pandas/scikit-learn/matplotlib/sympy/torch/tensorflow/jax.
The snapshot is informative, not a container lock; exact reproduction may still
require the original lockfile.

### 7. Reproducibility classification

| Condition | Classification | Status |
|---|---|---|
| no candidates | `not_attempted` | `partial` |
| no reference values | `not_attempted` | `partial` |
| every comparison pass | `reproduced` | `ok` |
| at least one pass and at least one non-pass | `partially_reproduced` | `partial` |
| candidates ran, no pass | `not_reproduced` | `partial` |
| no candidate ran | `not_attempted` | `partial` |

The classification is about the supplied reference/tolerance, not about the
paper's truth. "Reproduced" means "within declared tolerance under this
environment", not "the science is confirmed".

## Contract handling

`output_contract` preserved verbatim. Aliases: `reproduction`/`reproducibility` ->
`reproducibility`; `candidates`/`runs` -> `candidates`; `comparison`/`results` ->
`comparison`; `environment`; `reference_values`/`references`; `attribution` ->
`candidates`. Unknown keys become `null` and are listed in
`contract_compliance.unmapped`.

## Failure handling

| Situation | Action |
|---|---|
| No candidates | `not_attempted`, `partial`, missing implementation/repository |
| No reference values | candidates may run but comparison is `not_attempted` |
| Candidate missing file | `failed`, `missing_file_or_command` |
| Missing dependency | `failed`, `missing_dependency` |
| Timeout | `timeout`, attribution; no partial output invented |
| Non-zero exit | `failed`, stderr in log |
| Metric absent | `not_reported`; no 0 imputation |
| Metric outside tolerance | `fail`; attribution; target unchanged |
| Only synthetic trial supplied | record "not original authors' code/physics"; do not claim full reproduction |
| Full dataset/PMLB absent | record missing; do not simulate |
| GPU/OS mismatch | record environment difference; attribution hypothesis only |
| Permission denied | `failed`, reason; do not retry outside sandbox |

## Limits

- Only supplied candidates/reference values are tested; no reimplementation.
- Metric parsing is heuristic; custom output formats may need a JSON/CSV metric.
- A single seed does not establish statistical stability.
- Environment is recorded, not containerized.
- Attribution is correlational; a parameter difference is not proven to cause the
  deviation without controlled runs.
- No guarantee that a candidate is the authors' original code.
- No GPU/driver reproduction; CPU-only snapshot may be incomplete.

## Minimal example

`examples/mini_case.json` + `mini_candidate_a.py` + `mini_candidate_b.py` are
labelled **SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER**. Reference:
`y_final = 0.348678`, absolute tolerance 0.01.

- A (dt=0.1, 10 steps): `0.348678` -> pass.
- B (dt=0.2, 5 steps): `0.32768` -> fail, attributed to deviation plus
  implementation/parameter difference.

Expected: `partially_reproduced`, `status: partial`, 1 pass, 1 fail. See
`examples/expected.md`.

```bash
python "$SKILL_DIR/scripts/run.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --out /tmp/mini_num --work /tmp/mini_num_work
python "$SKILL_DIR/scripts/validate.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --result /tmp/mini_num/result.json
```

## Files

```
SKILL.md
scripts/run.py                 discovery, subprocess run, metrics, comparison, attribution
scripts/validate.py            run/comparison/classification integrity
scripts/selftest.py            Euler demo + CSV/tolerance/isolation/failure/matching regressions
scripts/reading_common.py      shared IO/PDF/validation helpers
references/method.md           execution, tolerance and attribution rules
references/output-contract.md  schema and invariants
references/failure-modes.md    missing code/deps/data and mismatch handling
examples/mini_case.json        synthetic 2-candidate case
examples/mini_candidate_a.py   matching candidate
examples/mini_candidate_b.py   deviating candidate
examples/mini_paper.txt        synthetic reference statement
examples/expected.md           expected synthetic output
```

Version 1.1.0. Python 3.10+; subprocess/R/Julia support depends on installed
runtimes.
