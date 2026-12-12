# Method — experiment interpretation and anomaly analysis

## 1. Schema detection

The loader reads the first table from `data_files`/the input directory. Column
roles:

- explicit `x`, `y`, `group`, `batch`, `control`, `unit` override;
- otherwise the first numeric column with the most unique values is x;
- the next numeric column is y;
- a low-cardinality string/numeric column is a group/batch candidate;
- a binary/zero-dose column may be a control indicator.

Trace tables are detected by `trace_id` + x + y; computational tables by a
categorical label plus ≥2 numeric features.

## 2. Observations

For each group/series: n, mean, SD, median, IQR, min/max, missing. For a
time/dose series: slope, change point, initial/final level. Every row in
`observations.csv` has `id`, `statement`, `value`, `n`, `unit`, `source`, `kind`.
No explanatory clause is allowed in `statement`.

## 3. Trend

- OLS `y ~ x`: slope, 95% CI, exact p (scipy if present; normal approximation
  otherwise with a recorded caveat), R².
- Mann-Kendall: S, tau, two-sided p (normal approximation with tie correction).
- Change point: maximum mean-shift over interior splits (or segmented least
  squares); only reported if the improvement exceeds a noise threshold.
- Assumptions: linearity, independence, equal variance; recorded per series.

## 4. Anomalies

```
robust_z = 0.6745 * (y - median(y)) / MAD(y)
flag if |robust_z| > 3.5
```

If MAD=0, use the IQR rule (`y < Q1 - 1.5 IQR` or `y > Q3 + 1.5 IQR`) and
disclose the fallback. Each anomaly row records the rule, x, y, group, robust z
and a **candidate** artifact (batch, saturation, transcription, boundary) only
when the corresponding check supports it.

## 5. Batch, control, saturation

**Batch**: per-batch n/mean/SD, between-batch range, and a confound check —
whether batch is nested in group or aligned with x. A batch-associated pattern is
listed as a candidate explanation before a biological one.

**Control**: control presence, n, mean/range; response relative to control. If no
control, every comparative observation gets a caveat and the control check is
`absent`.

**Saturation**: for monotone x, compare the slope in the upper x tercile with the
lower tercile; if the upper slope is within noise of zero, flag `saturated` (or
`possible` when the evidence is weak) and exclude the plateau from slope claims.

## 6. Hypotheses

Candidate classes, in priority order:

1. **artifact** — data quality, batch, control absence, saturation;
2. **design** — confounding, selection, n/power, measurement;
3. **biological/mechanistic** — only after the above are weakened.

Generation uses the observed pattern:

- monotone trend → “x affects y monotonically”, “a latent variable tracks x”,
  “measurement drift”, “saturation”;
- group difference → “group effect”, “batch/confound”, “selection”;
- anomaly → “single-event artifact”, “batch-specific effect”, “boundary/
  saturation”, “transcription error”;
- no trend → “no detectable effect”, “power too low”, “range too narrow”.

Ranking:

```
rank_score = prior_weight × consistency_with_observations × discriminating_power
prior_weight: high=1.0, medium=0.7, low=0.4
```

Each hypothesis row has `evidence_for`, `evidence_against`,
`discriminating_followup`, `status=hypothesis_only`. The words “proves”,
“demonstrates mechanism”, “causes” are not allowed in a hypothesis statement
without an interventional design.

## 7. Follow-ups

A follow-up is included only if it separates at least two ranked hypotheses. It
has:

- `question`;
- `design` (e.g. batch-balanced replication, control rescue, dose–response with
  an intermediate dose, fresh aliquot re-measurement);
- `readout`;
- `decision_rule` (what result would move which hypothesis);
- `cost_time`;
- `discriminates` (hypothesis ids).

The top follow-up is the cheapest one that separates rank 1 and rank 2.

## 8. Trace tables

Per trace:

- initial slope (first 20%);
- final slope (last 20%);
- max load;
- bending point (max second-difference/curvature);
- residual curvature after a two-segment fit;
- monotonicity.

Trace anomalies use robust z over the 8 trace-level features; a trace outside the
range on bending point or stiffness is flagged with the feature and direction.

## 9. Computational experiment

For a labelled feature table:

- stratified k-fold (default 5), seed fixed;
- estimators: `logistic` (one-vs-rest logistic regression) and `knn` (k nearest
  centroids/neighbours) by default;
- per fold accuracy, macro-F1, macro-recall;
- mean ± SD per estimator;
- paired difference across folds with a paired t-test p-value when scipy is
  available;
- report labelled **“Computational experiment”**; results describe estimator
  behaviour on that dataset, not a biological effect.

## 10. Determinism

Seed fixed (`SEED=20261212`); group order sorted; fold assignment seeded. The same
table produces the same observations, anomalies and folds.
