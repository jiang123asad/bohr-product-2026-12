# Numerical method reproduction

Run candidate implementations, record command/environment/stdout/stderr, parse
metrics, compare with paper values under pre-declared tolerances, and attribute
deviations. Missing original code/data/repositories stay missing.

Submission for `challenge-da62e8d4` (Bohr Product 2026-12, numerical methods).

## Quick start

```bash
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work --timeout 120
python scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
```

Requirements: Python 3.10+. Candidate runtimes depend on the supplied method
(Python built in; R/Julia only if installed). No network use by the Skill.

## What it does

1. Reads candidate specs from `case.candidates` / `implementations` / `methods`;
   falls back to `.py/.R/.jl` files under `/input`.
2. Reads reference metrics from the case or `reference-values.csv`, preserving
   each row's `tolerance` and `tolerance_type` (`relative`, `absolute`, or `percent`).
3. Runs each candidate in a freshly recreated isolated directory with a timeout,
   no shell, `PYTHONHASHSEED=0`, single-thread defaults, and optional per-candidate env.
4. Captures command, exit code, duration, stdout/stderr, and environment
   (Python/platform/CPU/packages/env vars).
5. Parses finite metrics from stdout `key=value`, JSON, or CSV; first occurrence
   wins and ambiguous suffixes are not guessed.
6. Compares each metric: absolute error, relative error when the reference is nonzero,
   explicit absolute/relative/percentage tolerance limit, and pass/fail. Candidate
   overrides replace only matching global metrics and retain every other reference.
   Output from a non-zero/timed-out process cannot count as a pass.
7. Attributes: missing dependency, timeout, missing file/command, runtime error,
   metric not reported, deviation, cross-candidate difference, shared deviation.
8. Classifies `reproduced` / `partially_reproduced` / `not_reproduced` /
   `not_attempted`, with `ok` only for `reproduced`.

## Outputs

`result.json`, `reproduction-plan.json`, `environment.json`, `run-log.txt`,
`comparison.csv`, `results.csv`, `parameter-alignment.csv`, `attribution.md`, `report.md`.

## Status rules

- `ok`: all supplied reference metrics pass under the declared tolerances.
- `partial`: missing candidates/refs, any fail/error/timeout, or partial pass.
- `not_attempted`: no candidate or no reference value.
- The classification is about the supplied trial, not the paper's truth.
- Organizer synthetic trials are not claimed as the original authors' code,
  physics, or a full PMLB reproduction.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | triggers, schema, method, limits |
| `scripts/run.py` | discovery, execution, parsing, comparison, attribution |
| `scripts/validate.py` | run/comparison/classification checks |
| `scripts/selftest.py` | Euler + CSV/tolerance/isolation/failure/matching regressions |
| `scripts/reading_common.py` | shared IO/PDF/validation helpers |
| `references/method.md` | execution/tolerance/attribution rules |
| `references/output-contract.md` | schema |
| `references/failure-modes.md` | missing code/deps/data, mismatch |
| `examples/mini_case.json` | synthetic 2-candidate case |
| `examples/mini_candidate_a.py` | matching candidate |
| `examples/mini_candidate_b.py` | deviating candidate |
| `examples/mini_paper.txt` | synthetic reference statement |
| `examples/expected.md` | expected synthetic output |

## Self-check

```bash
python scripts/selftest.py
```

Expected: `SELF-TEST PASS`. The test preserves the two Euler results: A matches
the synthetic reference (pass), B uses `dt=0.2` and deviates (fail). It checks
partial classification, both attribution codes, environment snapshot, validator
exit 0, A-only `reproduced`/`ok`, and no-code `not_attempted`. Added regressions
cover CSV reference/metric ingestion, per-reference and candidate-scoped absolute
tolerances, quoted command strings, per-candidate timeout/env, stale-work
contamination, crashed processes that print target values, duplicate/ambiguous
metric names, persisted validation, and rejection of tampered error fields. Finalist
regressions cover single-object references, per-metric override merging, percentage
tolerances, and zero-reference relative-error semantics.

## Limits

- No reimplementation; only supplied candidates run.
- No original data/repository if absent; no synthetic substitution.
- Metric parsing is heuristic; custom outputs need JSON/CSV/stdout `key=value`.
- One seed is not a stability study.
- Environment is recorded, not containerized.
- Attribution is a hypothesis, not a controlled causal test.
- No GPU/driver snapshot.
- Arbitrary candidate code runs with the user's permissions; use a disposable
  environment for untrusted code.

## Maintenance

Version 2.0.0. Add metric formats in `parse_metrics`, attribution rules in
`attribution_for`, tolerance handling in `compare`, and AST parameter rules in
`build_parameter_alignment`; rerun `selftest.py`.

No credentials, no network, no author-specific files.
