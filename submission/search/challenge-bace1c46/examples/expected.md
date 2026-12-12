# Expected result — synthetic quality-appraisal example

> **SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.** All four studies, quotes,
> trial identifiers and sample sizes are invented. The numbers below are this
> package's output on `mini_case.json`, not an official result and not a claim
> about any real paper.

```bash
python scripts/run.py \
  --input examples/mini_case.json --task examples/none.md --out /tmp/quality_mini
python scripts/validate.py \
  --input examples/mini_case.json --result /tmp/quality_mini/result.json
```

## Expected summary

| Item | Value |
|---|---|
| `status` | `partial` (s3 is abstract-only) |
| studies | 4 |
| designs | `rct=2`, `cohort=1`, `systematic_review=1` |
| full text / abstract only | 3 / 1 |
| domain judgments | `low=12`, `some_concerns=2`, `high=2`, `not_reported=6`, `not_applicable=0` |
| studies with ≥1 high-risk domain | 1 (s2) |
| studies with ≥3 NR domains | 1 (s3) |
| `needs_review` | 3 |
| agent judgments | 0 by default |

## Per-study expectation

### s1 — well-reported RCT

Design `rct`; full text; direct; precision `adequate` (240 participants + effect
+ 95% CI); reporting 17/20 = 0.85; **overall confidence `high`**; overall risk
`some_concerns` because one domain is unassessed.

| Domain | Judgment | Anchor |
|---|---|---|
| randomization_process | low | "randomly assigned using a computer-generated sequence" |
| deviations_from_intervention | not_reported | no ITT statement |
| missing_outcome_data | low | "5% were lost to follow-up; multiple imputation..." |
| measurement_of_outcome | low | "Participants and outcome assessors were blinded." |
| selective_reporting | low | "pre-registered" |

`high_risk_domains=[]`; `not_reported_domains=["deviations_from_intervention"]`.
The missing ITT statement is **not** scored as high risk.

### s2 — cohort with explicit problems

Design `cohort`; full text; directness `partial` (no placebo comparator);
precision `adequate` (1,200 participants + effect + CI); reporting 10/17 =
0.5882; **overall confidence `very_low`**; overall risk `high`.

| Domain | Judgment | Anchor |
|---|---|---|
| confounding | some_concerns | "adjusted for using multivariable regression" conflicts with "residual confounding may remain" |
| selection | not_reported | no sampling-frame description |
| classification | low | "Outcome was ascertained from medical records." |
| missing_data | high | "30% of participants had missing outcome data" |
| outcome_measurement | low | "medical records" |
| selective_reporting | high | "The analysis was not pre-registered." |

`high_risk_domains=["missing_data","selective_reporting"]`;
`not_reported_domains=["selection"]`.
This is the key contrast: the 30% missingness and the explicit lack of
pre-registration are `high` because they are stated, while the absent sampling
description is `not_reported` and does not become high.

### s3 — abstract only

Design `rct`; `full_text_available=false`; `text_source=abstract`; directness
`partial` (no "adults", no comparator); precision `very_limited` (n=40, p only);
reporting 3/20 = 0.15; **overall confidence `low`**; overall risk
`some_concerns`.

| Domain | Judgment |
|---|---|
| randomization_process | some_concerns ("A randomized trial"; no method) |
| deviations_from_intervention | not_reported |
| missing_outcome_data | not_reported |
| measurement_of_outcome | not_reported |
| selective_reporting | not_reported |

`high_risk_domains=[]`. Four unassessed domains are an evidence gap, not four
high-risk findings.

### s4 — systematic review

Design `systematic_review`; full text; direct (setting not stated → unknown, not
mismatch); precision `limited` (CI/effect, no sample size); reporting 13/21 =
0.619; **overall confidence `moderate`**; overall risk `low`.

| Domain | Judgment |
|---|---|
| protocol | low (PROSPERO) |
| search | low (PubMed, Embase, Cochrane, search strategy) |
| study_selection | low (two reviewers, independent screening) |
| risk_of_bias | low (RoB 2) |
| synthesis | low (random-effects, I2) |
| publication_bias | low (funnel plot, Egger) |

`high_risk_domains=[]`; `not_reported_domains=[]`.

## Other checks

- `scoring.numeric_quality_score` is `null`; `scoring.impact_factor` is `null`.
- Every `low`/`some_concerns`/`high` domain has at least one verbatim quote with
  a section and offset.
- `not_reported_domains` and `high_risk_domains` are disjoint for every study.
- `output_contract` is echoed verbatim.
- `validate.py`: `ok: true`, 0 errors, 0 warnings.
- Two runs produce identical study arrays and counts.
- `--judgments examples/mini_judgments.json`: s3 `randomization_process` becomes
  `low` with `rule_id=AGENT`, `appraisal_mode=mixed`, and
  `agent_judgments_applied=1`.
- An override with a quote that is not in the text is rejected; the heuristic
  `not_reported` is kept and a warning is recorded.
- Empty studies → `status=empty`; missing case → `status=error` with the path in
  `missing`.

## Limits shown by this example

- The RCT's ITT domain is unassessed because the text never says it; that is
  reported as `not_reported`, not guessed.
- The cohort's confounding judgment is `some_concerns` because the authors
  themselves mention residual confounding.
- The abstract-only trial cannot support a confident appraisal; confidence is
  capped at low.
- No numeric quality score or impact factor is produced at any point.
