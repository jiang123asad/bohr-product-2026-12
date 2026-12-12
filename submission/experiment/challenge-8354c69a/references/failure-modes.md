# Failure modes — experiment interpretation and anomaly analysis

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No table | discovery empty | `status: empty` | invent observations |
| No numeric y | type detection | `partial`; schema description only | treat a label as a continuous outcome |
| No control | control field absent | comparative claims caveated; `control_present=false` | compare as if controlled |
| No batch column | batch absent | `not_applicable` | assume no batch effect |
| Batch confounded with group | cross-tab | candidate artifact before biology | claim a group effect |
| Constant y | SD=0 | no trend; zero variance | report a slope |
| MAD=0 | robust scale | IQR fallback; disclose | divide by zero |
| Too few points | n<4 per series | descriptive only | fit a trend |
| Change point weak | improvement threshold | no change point | overfit a break |
| Saturation ambiguous | slope comparison | `possible`; keep region flagged | exclude data silently |
| Anomaly without artifact check | anomaly row | candidate artifact only with support | assert contamination |
| No discriminating follow-up | linkage check | drop the hypothesis from the top rank or add one | propose “further study” |
| Hypothesis stated as fact | wording scan | rewrite as `hypothesis_only` | say “proves/causes” |
| Trace malformed | missing x/y/trace_id | skip trace; report | fabricate a bending point |
| Computational labels missing | no label column | no split; report | invent labels |
| Class with <2 members | stratified split | report; reduce folds or skip | silently leak |
| scipy/numpy missing | ImportError | recorded capability note; approximate/omit | invent a p-value |

## Escalation

- A pattern explained by batch, missing control or saturation must be presented
  as a candidate artifact first; a biological hypothesis cannot outrank it without
  evidence.
- If no follow-up can distinguish the top hypotheses, say the question is not
  identifiable with the current design.
- Trace and computational sections are descriptive; do not promote them to
  mechanism.

## Validation failures

`validate.py` exits 1 when:

- an observation lacks n or unit;
- a hypothesis is not `hypothesis_only`;
- a hypothesis has no evidence-for/against or no follow-up;
- a follow-up does not name ≥2 hypotheses it discriminates;
- anomalies lack a rule;
- batch/control/saturation checks are missing when their columns exist;
- the trace section lacks `trace_features.csv` when traces exist;
- the computational section lacks 5 splits × 2 estimators or the
  “Computational experiment” label;
- the contract changed.
