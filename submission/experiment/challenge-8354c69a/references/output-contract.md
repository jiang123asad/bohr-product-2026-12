# Output contract — experiment interpretation and anomaly analysis

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`. Recognized contract keys
are aliased at the top level.

## `interpretation.md`

Sections:

1. question and data;
2. observations (n, unit, pattern);
3. trend/association (with assumptions);
4. anomalies and candidate artifacts;
5. batch, control, saturation and data-quality checks;
6. ranked hypotheses (evidence for/against);
7. discriminating follow-ups;
8. trace section (when present);
9. computational experiment (when present);
10. limits — no mechanism from these data.

## `observations.csv`

`id, statement, value, n, unit, source, kind` (`descriptive|trend|group_diff|
anomaly|artifact`). The `statement` contains no explanation.

## `trend.json`

Per series:

```json
{
  "group": "treated",
  "n": 20,
  "ols": {"slope": 0.42, "ci95": [0.21, 0.63], "p": 0.0004, "r2": 0.61},
  "mann_kendall": {"tau": 0.58, "p": 0.0002, "trend": "increasing"},
  "change_point": {"x": 12.0, "delta": 1.8, "supported": true},
  "assumptions": ["linearity", "independence", "equal variance"],
  "saturated": false
}
```

## `anomalies.csv`

`row, x, y, group, robust_z, rule, severity, candidate_artifact`.

## `hypotheses.csv`

`id, statement, rank, prior, evidence_for, evidence_against,
discriminating_followup, status`. `status` is always `hypothesis_only`.

## `followups.csv`

`id, question, design, readout, decision_rule, cost_time, discriminates`.

## `data_quality.json`

`rows, columns, missing, duplicates, numeric_columns, unit, unit_ambiguity,
range_checks, notes`.

## `batch_effect.json`

`batch_column`, `levels`, per-batch `n/mean/sd`, `between_batch_range`,
`confounded_with_group`, `confounded_with_x`, `candidate_artifact`.

## `control_check.json`

`control_present`, `n`, `mean`, `range`, `response_vs_control`,
`caveat` (`absent` when no control).

## `saturation.json`

`checked`, `saturated`, `region`, `upper_slope`, `lower_slope`, `note`.

## `trace_features.csv`

`trace_id, n, initial_slope, final_slope, max_load, bending_point,
residual_curvature, monotonic`.

## `trace_anomalies.csv`

`trace_id, feature, value, robust_z, direction, reason`.

## `computational_experiment.json`

```json
{
  "type": "computational",
  "dataset": "iris",
  "n": 150,
  "splits": 5,
  "estimators": ["logistic", "knn"],
  "seed": 20261212,
  "fold_metrics": [{"estimator": "logistic", "fold": 1, "n_test": 30,
                    "accuracy": 0.97, "macro_f1": 0.97, "macro_recall": 0.97}],
  "summary": {"logistic": {"accuracy_mean": 0.97, "accuracy_sd": 0.02}},
  "comparison": {"estimators": ["logistic", "knn"], "mean_difference": 0.02,
                 "paired_t_p": 0.3, "n_splits": 5},
  "note": "Computational experiment only; not a biological effect."
}
```

## `fold_metrics.csv`

`estimator, fold, n_test, accuracy, macro_f1, macro_recall`.

## Status semantics

- `ok`: a table was read, observations written, hypotheses/follow-ups generated,
  required checks present.
- `partial`: no numeric y, no control, too few points for a trend, missing scipy/
  numpy, malformed trace, or computational split failure.
- `empty`: no table.
- `error`: unreadable case.

## Explanation rule

Every explanatory statement is in `hypotheses.csv` with
`status=hypothesis_only`; no hypothesis is presented as a result. The report
must state that observational data cannot establish mechanism.
