---
name: experiment-interpretation-anomaly
description: Interpret a supplied experimental table without turning correlation into mechanism. It separates observations from explanations, tests trend/change/association with assumptions recorded, flags anomalies against a stated rule, checks batch, control, saturation and data-quality artifacts before invoking biology, ranks alternative hypotheses with discriminating follow-ups, and handles bending-trace and computational-experiment tables as their own evidence types. Use when a task asks what a result means, why an anomaly occurred, which explanation is best, what to do next, or to audit a claim against controls and batches.
---

# Experiment interpretation and anomaly analysis

This Skill answers “what do these data show, and what could explain it?” — not
“what is the mechanism?” Observations are written as measured patterns with n and
uncertainty. Explanations are labelled hypotheses with a rank, a rationale, and a
follow-up that could distinguish them. Batch, control, saturation and data-quality
checks run **before** any biological explanation, because those are the cheapest
explanations and the ones most often skipped.

## When to use

Use when the input contains:

- an experimental table (time series, dose-response, group comparison, batch
  runs, bending traces, omics-style features);
- a question about trend, anomaly, inconsistency, batch effect, control failure,
  saturation, or “what does this mean”;
- a request for alternative explanations, follow-up experiments, or a claim
  audit;
- a computational-experiment table (e.g. an Iris-like benchmark) where the
  “experiment” is model comparison, not a wet-lab run.

Typical triggers: `interpret`, `what does this mean`, `anomaly`, `outlier`,
`batch effect`, `control`, `saturation`, `alternative explanations`,
`follow-up`, `结果解读`, `异常`, `批次`, `对照`, `饱和`, `后续实验`.

Do not use for: causal inference from observational data, mechanistic modelling
without a specified model, or fabricating a follow-up result.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | data path, optional roles (`x`, `y`, `group`, `batch`, `control`, `unit`), question, contract |
| `/input/task.md` | no | interpretation question |
| data table | yes | CSV/XLSX/JSON/SQLite |
| trace table | optional | bending/force-displacement traces (`trace_id`, x, y) |
| computational table | optional | features + label for split/estimator comparison |

Schema detection is generic: the first numeric column with the most unique values
is the x/time candidate; the next numeric column is y; a low-cardinality column
is a group/batch candidate. Explicit case roles override detection.

## Outputs

| File | Purpose |
|---|---|
| `interpretation.md` | question, data, observations, trend/association, anomalies, artifact checks, hypotheses, follow-ups, limits |
| `observations.csv` | observation id, statement, value, n, unit, source, kind |
| `trend.json` | per series: OLS slope/CI/p, Mann-Kendall tau/p, change point, monotonicity |
| `anomalies.csv` | row, x, y, group, robust z, rule, severity, candidate artifact |
| `hypotheses.csv` | id, statement, rank, prior, evidence for/against, discriminating follow-up, status `hypothesis_only` |
| `followups.csv` | id, question, design, readout, decision rule, cost/time, discriminating between |
| `data_quality.json` | rows, missing, duplicates, types, unit ambiguity, range checks |
| `batch_effect.json` | batch levels, per-batch n/mean, between-batch spread, confound with group/x |
| `control_check.json` | control present, n, mean/range, response vs control, caveat |
| `saturation.json` | plateau detection, saturation flag, excluded region |
| `trace_features.csv` | per trace: initial/final slope, max load, bending point, residual curvature |
| `trace_anomalies.csv` | trace-level anomaly and reason |
| `computational_experiment.json` | splits, estimators, fold metrics, comparison |
| `fold_metrics.csv` | per-fold metric per estimator |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty |

## Workflow

### 1. Run

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

The script detects the table type (generic / bending trace / computational) and
writes the relevant sections.

### 2. Read observations before explanations

`interpretation.md` starts with the observation list. Each observation has a
number, n and unit. If an observation is not supported, it is not written.

### 3. Check artifacts before biology

Read `data_quality.json`, `batch_effect.json`, `control_check.json` and
`saturation.json`:

- missing/duplicate/unit ambiguity;
- batch spread and whether batch is confounded with group/time;
- control n and response;
- plateau/saturation region.

A pattern that coincides with a batch, a missing control or saturation is
reported as a candidate artifact **before** a biological hypothesis.

### 4. Compare hypotheses

`hypotheses.csv` is ranked. Each row has:

- `statement` (a possible explanation, not a fact);
- `rank`, `prior` (`high|medium|low`), `evidence_for`, `evidence_against`;
- `discriminating_followup` (the id of a follow-up that separates it from the
  next hypothesis);
- `status: hypothesis_only`.

No row may say “proves” or “demonstrates mechanism”.

### 5. Choose a discriminating follow-up

`followups.csv` lists the design, readout, decision rule, cost/time and which
hypotheses it separates. The top follow-up is the one that most cheaply
distinguishes the top two hypotheses.

### 6. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` checks observation/explanation separation, hypothesis ranking,
follow-up linkage, batch/control/saturation disclosure, trace/computational
section consistency and contract preservation.

## Method and rubric

1. **Observations.** Numeric summaries with n and unit: mean/median, SD/IQR,
   range, slope, change point. No interpretation in this table.
2. **Trend.** OLS with slope, 95% CI and exact p; Mann-Kendall tau/p for monotone
   association; a change point by maximum mean-shift or segmented least squares;
   monotonicity flag. Assumptions (linearity, independence, equal variance) are
   recorded, not assumed silently.
3. **Anomalies.** Robust z = `0.6745*(y - median)/MAD`; flag `|z| > 3.5`;
   fall back to IQR rule when MAD=0. Each anomaly gets a candidate artifact
   (batch, saturation, transcription, boundary) only if the check supports it.
4. **Batch.** Per-batch n/mean/SD, between-batch range, and a confound check:
   is batch nested in group or aligned with time? A batch effect is a candidate
   explanation, not automatically a nuisance.
5. **Control.** Control presence, n, mean/range; response relative to control;
   if absent, every comparative claim gets a caveat.
6. **Saturation.** Fit a monotone/plateau check; flag the region where additional
   x does not change y beyond noise; exclude it from slope claims.
7. **Hypotheses.** Generate from evidence classes, not from a fixed story:
   - artifact (batch, control, saturation, data quality);
   - design (confounding, selection, n);
   - biological/mechanistic (only when the above are ruled out or weakened).
   Rank by prior × consistency with observations × discriminating power. Each
   hypothesis must have evidence for and against.
8. **Follow-ups.** For each top hypothesis, a feasible experiment with a readout
   and a pre-specified decision rule that would change the ranking. A follow-up
   that cannot distinguish hypotheses is not included.
9. **Trace tables.** Per trace: initial slope, final slope, max load, bending
   point (max curvature), residual curvature; anomaly if the bending point or
   stiffness is outside the robust range. Trace-level conclusions stay
   descriptive.
10. **Computational experiments.** For a labelled feature table: stratified
    k-fold splits (default 5), two estimators (e.g. logistic regression and a
    nearest-centroid/naive baseline), per-fold accuracy/F1, mean/SD, paired
    comparison. The report calls it a **computational experiment**, not a
    wet-lab result.
11. **No mechanism from correlation.** Every explanatory sentence is a
    hypothesis with `status: hypothesis_only`. The word “proves” is prohibited.

### Quality bar

- Every observation has n and unit.
- Every anomaly has a rule and a candidate artifact check.
- Batch/control/saturation are checked before a biological explanation.
- Hypotheses are ranked, have evidence for and against, and link to a
  discriminating follow-up.
- No causal/mechanistic assertion is stated as fact.

## Failure handling

| Situation | Action |
|---|---|
| No table | `status: empty` |
| No numeric y | `partial`; describe schema only |
| No control | comparative claims caveated; control check `absent` |
| No batch column | batch check `not_applicable` |
| Constant y | no trend; report zero variance |
| MAD=0 | IQR fallback; disclose |
| Too few points for a trend | descriptive only |
| Change point unsupported | no change point |
| Saturation ambiguous | flag `possible`, do not exclude |
| Trace malformed | skip trace, report |
| Computational labels missing | no split; report |
| Class with <2 members | stratified split may fail; report |

## Limits

- Observational data cannot establish mechanism; the Skill deliberately stops at
  ranked hypotheses.
- Change-point and saturation detection are simple; they are not a full
  segmented regression model.
- Robust z assumes an approximately symmetric core; small n reduces power.
- Batch confounding cannot be resolved by statistics alone.
- Computational-experiment results apply to that dataset/split, not to the
  scientific question.

## Minimal synthetic example

`examples/mini_case.json` + `examples/mini_results.csv`: 41 observations,
2 groups, a batch column, a control, a trend, one injected anomaly, a plateau.

- observations ≥40, trends ≥2, anomalies ≥1, hypotheses ≥5, follow-ups ≥1;
- control present;
- all hypotheses `hypothesis_only`;
- five interpretation sections present.

The self-test generates a `traces/` directory with 8 trace CSVs: ≥1 trace anomaly
and bending features. It also generates a labelled Iris-like table: 5 splits ×
2 estimators = 10 fold metrics, with a
comparison section labelled “Computational experiment”. See `examples/expected.md`.
