# Failure modes

## No candidate code

| Situation | Action |
|---|---|
| No `candidates` and no scripts under `/input` | `not_attempted`, `status: partial` |
| Missing original repository | recorded in `missing`; no reimplementation |
| Candidate path missing | candidate `not_attempted`; others continue |
| Inline code malformed | materialized; run fails with syntax/runtime error |
| Notebook only | not executed; `not_attempted` with reason |

The organizer's synthetic trial is explicitly not called the original authors'
code, physics, or a full PMLB reproduction.

## No data / no reference values

| Situation | Action |
|---|---|
| No reference values | candidates may run; classification `not_attempted` |
| Full dataset absent | recorded missing; no simulated data |
| Reference only in a figure | not extracted from pixels; `missing` |
| Reference unit differs | recorded; comparison is numeric only; unit mismatch is a limitation |
| Reference value ambiguous | first parse wins; quote/source retained; reviewer checks |

## Runtime failures

| Situation | Status | Attribution |
|---|---|---|
| Missing module | `failed` | `missing_dependency` |
| Timeout | `timeout` | `timeout` |
| Missing file/executable | `failed` | `missing_file_or_command` |
| Other non-zero exit | `failed` | `runtime_error` |
| Exit 0, no metric | `ran_no_metrics` | `metric_not_reported` |
| Permission denied | `failed` | `runtime_error` (no sandbox bypass) |
| GPU unavailable | `failed`/`ran` with CPU fallback | environment limitation |

A failed candidate does not stop the others. Its stdout/stderr is retained.

## Metric parsing

| Situation | Action |
|---|---|
| `key=value` | parsed |
| `key: value` | parsed |
| JSON nested | flattened with dot path |
| CSV `metric,value` | parsed |
| Table printed as prose | not parsed; metric not reported |
| Units attached | number kept; unit must be in reference |
| Multiple values for one key | first wins; not averaged |
| Ambiguous `train_rmse`/`test_rmse` for reference `rmse` | `not_reported`; no order-dependent guess |
| Scientific notation | parsed |
| NaN/inf string | not parsed as float; metric not reported |

No zero imputation.

## Tolerance / comparison

| Situation | Action |
|---|---|
| Tolerance missing | default 0.05 relative; recorded |
| Tolerance type invalid | validator error; comparison records it |
| Observed outside limit | `fail`; target unchanged |
| Observed equals limit | pass (`<=`) |
| Reference zero with relative tolerance | limit 0; any nonzero difference fails |
| All candidates fail identically | `shared_deviation_from_reference`; no proof of cause |
| One candidate fails, one passes | `implementation_or_parameter_difference` hypothesis |
| Metric names differ slightly | exact or unique suffix match; otherwise not reported |
| Work directory reused | candidate run directory is recreated; stale metrics are excluded |
| Failed process prints target metric | diagnostic only; comparison `not_reported`, never a pass |

## Environment / reproducibility

| Situation | Action |
|---|---|
| Different Python/NumPy | recorded; attribution hypothesis, not proof |
| Different BLAS/threads | recorded env; results may differ |
| No seed | not a stability claim; single run only |
| GPU/driver absent | recorded; no GPU claim |
| OS difference | recorded; exact reproduction not claimed |
| Lockfile absent | limitation; environment snapshot is not a container |
| Full benchmark absent | missing; no full-reproduction claim |

## Contract / validation

| Situation | Action |
|---|---|
| Contract asks for a single score | comparison list + classification; unknown key null |
| Validator finds `pass` outside tolerance | fix comparison logic; do not edit observed |
| Validator finds classification mismatch | reclassify from actual pass/fail; never hand-edit status |
| Validator finds missing environment | rerun snapshot; do not invent versions |
| Candidate writes outside run dir | external effect; not sandboxed by the Skill |
| Candidate hangs | timeout kills it; a killed process is `timeout`, not `failed` |

## Scientific honesty

- `reproduced` means "within declared tolerance for the supplied trial", not
  "the paper is correct".
- A single seed does not establish robustness.
- Attribution is a ranked hypothesis; causal claims need controlled runs.
- Missing original code/data is not filled with synthetic data.
- A synthetic organizer trial is not the authors' implementation.
