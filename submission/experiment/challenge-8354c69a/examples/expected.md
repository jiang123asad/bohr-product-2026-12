# Expected result — synthetic interpretation fixtures

Engineering test only; not a real experiment or mechanism.

## Generic fixture

`examples/mini_case.json` + `examples/mini_results.csv` (the self-test also
temporarily generates the same table):

- 41 observations;
- two groups with a trend;
- a batch column and a control;
- one injected anomaly;
- a plateau/saturation region.

Expected:

| Item | Expected |
|---|---|
| observations | ≥40 |
| trends | ≥2 |
| anomalies | ≥1 |
| hypotheses | ≥5 |
| follow-ups | ≥1 |
| control present | true |
| hypotheses status | all `hypothesis_only` |
| interpretation sections | 5 required sections present |
| validator | `ok: true` |

The report must not claim mechanism; every explanatory row is a hypothesis with a
follow-up.

## Trace fixture

8 traces with one abnormal bending trace:

- `trace_features.csv` has 8 rows;
- `trace_anomalies.csv` has ≥1 row;
- `interpretation.md` contains “Bending traces”;
- bending point and stiffness features are present.

## Computational fixture

Iris-like labelled features:

- 5 stratified splits;
- 2 estimators;
- 10 fold-metric rows;
- a comparison block;
- the report labels it “Computational experiment” and says it is not a wet-lab
  result.

## Empty case

No table:

- `status: empty`;
- no hypotheses;
- uncertainty says no data were available.

## Expected files

`interpretation.md`, `observations.csv`, `trend.json`, `anomalies.csv`,
`hypotheses.csv`, `followups.csv`, `data_quality.json`, `batch_effect.json`,
`control_check.json`, `saturation.json`, `trace_features.csv`,
`trace_anomalies.csv`, `computational_experiment.json`, `fold_metrics.csv`,
`result.json`.

Some files exist only for the relevant table type; the report and `result.json`
say which sections were applicable.
