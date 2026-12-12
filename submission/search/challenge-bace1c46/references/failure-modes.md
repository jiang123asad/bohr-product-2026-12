# Failure modes: quality appraisal

The governing rule: **absence of evidence is reported as `not_reported`, never
as `high` risk, and never converted into a score.**

## Input and text

| Situation | Behaviour | Visible in |
|---|---|---|
| `case.json` missing | `status=error`; path in `missing`; no studies invented | `status`, `missing` |
| `case.json` unparseable | Same, with the parse error | `uncertainty` |
| No study container | `status=empty`; counts zero | `counts` |
| Study is a title string, not an object | Skipped by the study adapter; not silently appraised | `missing` (no records) |
| `full_text` present | Used; `text_source=full_text` | `study.text_source` |
| `sections` dict/list | Used with heading ranges; quotes carry the heading | `evidence.section` |
| Only `abstract` | Used; `full_text_available=false`; confidence capped at `low` | `warnings`, `overall_confidence` |
| No text at all | Domains all `not_reported`; design `unknown`; confidence `low` | `text_chars=0` |
| `.pdf` without `pypdf` | Warning; abstract used if available | `warnings` |
| `.pdf` unreadable | Warning; no text | `warnings`, `missing` |
| `.txt`/`.md` path missing | Warning; no text | `warnings` |
| HTML in text | Tags stripped; offsets refer to the stripped text | `text_chars` |

An abstract-only study is not a failed run. It is `partial`, and its confidence
is low because the evidence is thin.

## Design detection

| Situation | Behaviour |
|---|---|
| Explicit `study_type` matches a rubric | Label with confidence 0.9 |
| Explicit field unrecognised, text cue matches | Text cue wins, confidence 0.7 |
| Two designs cue equally | Priority order: review > RCT > diagnostic > cohort > case-control > cross-sectional > animal > in vitro > qualitative > modeling > case report > protocol |
| No design cue | `unknown`, confidence 0, generic rubric, confidence `low` |
| Review mentions "randomized trials" | Review priority wins; the review is the unit, not its included trials |

The package appraises the supplied document, not the studies a review cites.

## Domain judgments

| Situation | Behaviour |
|---|---|
| Domain not mentioned | `not_reported`; missing items listed; no quote |
| Only a generic mention ("randomized") | `some_concerns`, because the method detail needed for `low` is absent |
| Explicit method detail ("computer-generated sequence") | `low` with quote |
| Explicit negative evidence ("not pre-registered") | `high` with quote |
| Positive and negative evidence | `some_concerns`, both quotes retained |
| Strong cue negated ("not pre-registered") | Negation guard treats it as negative, not positive |
| 30% missing/withdrawn | `high`, overriding cue text |
| 15% missing/withdrawn | `some_concerns` |
| 5% missing/withdrawn | `low` |
| Domain not applicable to design | Rubric omits it or marks `not_applicable`; it is not forced into `not_reported` |
| Same domain twice in rubric | Programming error; validator sees duplicate counts and fails |

The negation guard looks for `not`, `no`, `never`, `without` immediately before
a strong cue. It is deliberately narrow; a negated cue in a different clause can
be missed, which is disclosed as a residual risk.

## Evidence anchors

| Situation | Behaviour |
|---|---|
| Cue found in a sentence | Quote expanded to sentence boundaries; offset, cue offset, section recorded |
| Sentence longer than 320 chars | Quote truncated with `...`; validator checks the prefix |
| Cue at the very start/end | Window clipped; quote still an exact substring |
| Cue appears twice | First occurrence used |
| Section headings absent | `section="text"` |
| Quote not found by validator | Structural error; rerun, do not hand-edit |
| Agent quote not found | Override rejected; warning; heuristic kept |
| Agent quote without offset | Accepted if the quote is verbatim somewhere |
| Agent non-`not_reported` judgment with no quote | Rejected |

## Reporting

| Situation | Behaviour |
|---|---|
| Item cue found | `reported` + evidence |
| Item not found | `not_reported`; no inference of poor conduct |
| Design-specific item not applicable | Not added to the checklist |
| Reporting completeness 0 | `0.0`, not null, when items exist |
| No items (should not happen) | `null` and validator warning |
| Checklist item count changes | Bump rubric version; do not compare old/new ratios |

`reporting_completeness` is not a quality score. A study can report every item
and still be at high risk of bias; the two outputs are separate.

## Directness, precision, applicability

| Situation | Behaviour |
|---|---|
| PICO supplied | Facet statuses and score |
| PICO absent, question present | Question-token coverage; facets empty; disclosed |
| PICO and question absent | `unknown` directness; applicability `unknown` |
| PICO term is a synonym not in text | Facet partial/mismatch; lexical limit disclosed |
| Setting term absent | `unknown`, not `mismatch` |
| Comparator absent in observational study | `mismatch`; directness downgraded to partial |
| Sample size `1,200` | Parsed as 1200 (commas removed) |
| Sample size absent | `null`; precision based on CI/effect/p only |
| Only p-value | `very_limited`; no power claim |
| Effect estimate in another scale | Quoted as reported; no conversion |
| Confidence interval absent | `confidence_interval_reported=false`; no interval invented |

## Overall confidence

| Situation | Confidence |
|---|---|
| Unknown design | `low` |
| Two or more high-risk domains | `very_low` |
| One high-risk domain | `low` |
| Abstract only | `low` |
| Directness indirect/unknown | `low` |
| Precision not reported/very limited | `low` |
| Three or more NR domains | `low` |
| Some concerns / partial / limited / reporting <0.75 | `moderate` |
| None of the above | `high` |

`overall_risk_of_bias` is independent: one high domain makes it `high` even if
overall confidence is `low`; many NR domains make it `some_concerns`, not
`high`.

## Agent overrides

| Situation | Behaviour |
|---|---|
| `--judgments` path absent | Heuristic only |
| File missing | Warning; heuristic only |
| Unknown study id | Warning; ignored |
| Unknown domain | Warning; ignored |
| Invalid judgment label | Warning; ignored |
| Quote not verbatim | Warning; ignored |
| Design override invalid | Ignored |
| Overall confidence override invalid | Ignored |
| Applied override | `rule_id=AGENT`, `appraisal_mode=mixed`, count reported, uncertainty discloses |
| Agent tries to add a score | No field exists; validator rejects non-null `scoring` |

## Contract and validation

| Situation | Behaviour |
|---|---|
| `output_contract` absent | `null`; `present=false` |
| Known contract key | Filled from result or alias |
| Unknown contract key | `null` + `unmapped` |
| Contract asks for `quality_score` | `null` + `unmapped`; `scoring.reason` explains |
| Contract not echoed verbatim | Validator error |
| Source edited after run | Source hash mismatch |
| Artifact edited after run | Artifact hash mismatch |
| Output dir missing | Created |
| Output dir not writable | Exception; no success claim |
| `validate.py` exit 1 | Fix input/rule and rerun; do not patch JSON |

## Validation failures and likely causes

| Error | Cause | Fix |
|---|---|---|
| `study coverage mismatch` | id changed or a study dropped | preserve input ids and order |
| `quote not verbatim in study text` | text normalisation changed or quote edited | rerun; never edit a quote |
| `low without evidence` | rule fired without a quote | add the cue or downgrade to NR |
| `a domain is both not_reported and high risk` | list bookkeeping bug | fix `derive_overall` |
| `high_risk_domains does not match domain judgments` | stale list after override | rerun `derive_overall` |
| `reporting_completeness mismatch` | item status changed after ratio | recompute from items |
| `numeric_quality_score must be null` | score was added | remove it; the package does not score |
| `impact_factor must be null` | metric was invented | remove it |
| `output_contract was not preserved verbatim` | contract was rewritten | echo the input object |
| `artifact hash mismatch` | artifact edited | rerun |

## Non-goals and residual risks

- The appraisal is not peer review and not a GRADE panel.
- `not_reported` is an evidence gap, not proof of low or high risk.
- Cue-based reading cannot resolve implicit methods, unusual designs, or
  contradictions requiring domain expertise.
- Lexical PICO matching misses synonyms, translations and implied populations.
- An abstract can support only a shallow appraisal; confidence is capped.
- `reporting_completeness` depends on the checklist and is not comparable
  across different rubrics.
- No numeric quality score, impact factor, citation metric, or acceptance
  prediction is produced, because none is a validated property of the supplied
  text.
