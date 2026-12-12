# experiment-interpretation-anomaly

Describe what the data show, check artifacts first, and rank explanations with
discriminating follow-ups. Correlation never becomes mechanism.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Python 3.10+; `numpy`/`scipy` optional (trend p-values, computational experiment
fall back with a recorded capability note).

## Outputs

`interpretation.md`, `observations.csv`, `trend.json`, `anomalies.csv`,
`hypotheses.csv`, `followups.csv`, `data_quality.json`, `batch_effect.json`,
`control_check.json`, `saturation.json`, `trace_features.csv`,
`trace_anomalies.csv`, `computational_experiment.json`, `fold_metrics.csv`,
`result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, rubric, limits |
| `scripts/run.py` | generic/trace/computational interpretation |
| `scripts/validate.py` | observation/explanation checks |
| `scripts/selftest.py` | synthetic time-series + trace + Iris test |
| `scripts/common.py` | shared utilities |
| `references/method.md` | trend/anomaly/batch/hypothesis rules |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic time-series and expected result |

## Boundary

No causal/mechanistic claim. Batch confounding cannot be resolved by this
statistics. Change-point/saturation rules are simple. The computational
experiment describes estimator behaviour on a dataset, not a biological effect.
