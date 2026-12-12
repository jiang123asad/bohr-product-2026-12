# Method: structured, evidence-anchored quality appraisal

Version 1.0.0. This document is normative for `scripts/run.py` and
`scripts/validate.py`.

## 1. Unit of analysis

One study record is one unit. A record is a dictionary with an id (`study_id`,
`id`, `paper_id`, `record_id`, `document_id`, or a map key) and text in one of:

1. `full_text` / `fulltext` / `text` / `body` / `content` / `manuscript`;
2. `sections` / `section_texts` as `{heading: text}` or `[{heading, text}]`;
3. `abstract` / `summary` (abstract-only);
4. `path` / `file` / `pdf` pointing to `.txt`, `.md`, or `.pdf`.

Text is HTML-stripped and whitespace-normalised before offsets are computed.
Offsets are character offsets in the normalised text, not byte offsets.

`full_text_available` is true only when a non-abstract source yields more than
the abstract plus a small margin. An abstract-only study is appraised but its
overall confidence is capped at `low`.

## 2. Design identification

An explicit `study_type`, `design`, `study_design`, `design_type`, `method`, or
`article_type` field wins when it contains a known design label or cue. Otherwise
the title and first 4,000 characters are searched in this priority:

| Priority | Design | Example cues |
|---:|---|---|
| 1 | `systematic_review` | systematic review, meta-analysis, scoping review |
| 2 | `rct` | randomized controlled trial, randomly assigned, random allocation |
| 3 | `diagnostic` | diagnostic accuracy, index test, reference standard |
| 4 | `cohort` | prospective/retrospective cohort, follow-up study |
| 5 | `case_control` | case-control |
| 6 | `cross_sectional` | cross-sectional, population survey |
| 7 | `preclinical_animal` | mice, rats, animal model, in vivo |
| 8 | `in_vitro` | in vitro, cell line, organoid |
| 9 | `qualitative` | qualitative, semi-structured interview, thematic analysis |
| 10 | `modeling` | mathematical model, simulation, cost-effectiveness |
| 11 | `case_report` | case report, case series |
| 12 | `protocol` | study protocol, registered report |

If nothing matches, `design=unknown` with confidence `0.0` and the generic
rubric. An explicit field contributes confidence `0.9`; a text cue `0.7`.

## 3. Domain rubric

Each design has a fixed domain set. Domains are not silently added or removed.

| Design | Domains |
|---|---|
| RCT | randomization process; deviations from intended intervention; missing outcome data; measurement of outcome; selective reporting |
| Cohort | confounding; selection; classification; missing data; outcome measurement; selective reporting |
| Case-control | selection; classification; confounding; missing data; selective reporting |
| Cross-sectional | sampling; measurement; confounding; selective reporting |
| Systematic review | protocol; search; study selection; risk of bias; synthesis; publication bias |
| Diagnostic | patient sampling; index test; reference standard; flow/timing |
| Preclinical animal | randomization; baseline; allocation concealment; blinding; housing; attrition; selective reporting |
| In vitro | replication; controls; blinding; selective reporting |
| Qualitative | aim; design; recruitment; data collection; reflexivity; ethics; analysis; findings |
| Modeling | model structure; inputs; validation; selective reporting |
| Case report | description; follow-up; consent |
| Protocol | protocol completeness |
| Other / unknown | design appropriateness; sampling/measurement; analysis; selective reporting (generic) |

Every domain has three cue tiers:

- **strong** — explicit methodological detail that supports `low`;
- **weak** — the domain is mentioned but the detail is insufficient, yielding
  `some_concerns`;
- **negative** — explicit evidence of a problem, yielding `high`.

## 4. Judgment algorithm

For each domain, search for the first strong, weak and negative cue.

```
if negative cue found:
    if strong cue found: some_concerns   (conflict; both quotes retained)
    else:                high            (explicit negative evidence)
elif strong cue found:   low
elif weak cue found:     some_concerns
else:                    not_reported
```

A strong cue preceded by `not`, `no`, `never` or `without` is treated as
negative, not positive. This prevents `not pre-registered` from being read as
`pre-registered`.

For `missing_outcome_data`, `missing_data` and `attrition`, an explicit
percentage lost/withdrawn/missing overrides the cue result:

- `< 10%` → `low`;
- `10–19%` → `some_concerns`;
- `>= 20%` → `high`.

The percentage and its quote are recorded.

### Evidence

Every `low`, `some_concerns` and `high` judgment has at least one evidence
object:

```json
{"quote": "30% of participants had missing outcome data",
 "offset": 412, "cue_offset": 412, "section": "Methods"}
```

The quote is an exact substring of the normalised study text. It is expanded to
sentence boundaries and capped at 320 characters; a capped quote ends in `...`
and the validator checks the prefix. `section` is the heading whose range
contains the quote, otherwise `text`. `cue_offset` is the position of the matched
cue and is used only for negation detection.

`not_reported` has no evidence and lists the missing items:

```json
{"judgment": "not_reported",
 "not_reported_items": ["sequence generation method", "allocation concealment"]}
```

## 5. `not_reported` is not `high` risk

This is the central honesty rule.

- If the text does not report a domain, the judgment is `not_reported`.
- `not_reported` is never upgraded to `high` because of absence.
- `high` requires an explicit negative sentence.
- `not_reported_domains` and `high_risk_domains` are disjoint; a validator error
  is raised if they overlap or if either list disagrees with the domain array.
- Overall confidence is lowered when several domains are unassessed, but the
  risk-of-bias label is `some_concerns` or `unassessed`, never `high` on absence.

## 6. Reporting checklist

Reporting is descriptive, not a quality score. Common items: objective, design,
setting, participants, eligibility, intervention/exposure, comparator, outcomes,
sample size, statistical methods, effect estimates, adverse events, limitations,
funding/conflicts, registration/protocol, data availability. Design-specific
items add randomization/allocation/blinding/attrition (RCT), confounding
adjustment (observational), search/databases/selection/risk-of-bias/publication
bias (review), reference standard/blinding (diagnostic), randomization/blinding/
housing (animal), reflexivity/ethics (qualitative).

Each item is `reported` if any cue sentence is found, otherwise
`not_reported`. `reporting_completeness = reported_items / applicable_items`.
It is a coverage ratio, not a validated quality metric. No weighting, no
imputation, no "score".

## 7. Directness

If `pico` is supplied, each facet has a list of terms. A term matches when it
occurs as a normalised substring or when its content tokens are a subset of the
text's tokens. Facet status:

- `match` — at least 80% of terms occur;
- `partial` — 40–79%;
- `mismatch` — less than 40%;
- `unknown` — no terms supplied.

`setting` with no matching term is `unknown`, not `mismatch`, because a study
may simply omit the setting.

Core facets are population, intervention/exposure and outcome. Overall:

- `direct` — all three core facets `match`; comparator and setting do not
  contradict;
- `partial` — mean core score ≥ 0.5, or a comparator/setting mismatch;
- `indirect` — mean core score > 0 but < 0.5;
- `unknown` — no PICO and no usable question.

Without PICO, question content tokens are matched against the text and reported
as `question_coverage`; the output states that facet-level directness is
unavailable. This is coarser and is disclosed in `uncertainty`.

## 8. Precision

Only reported values are extracted:

- sample size: `n = 1,200`, `240 participants`, `sample size of 80`;
- 95% CI: `95% CI`, `95% confidence interval`;
- effect estimate: hazard/odds/risk ratio, mean difference, difference,
  reduction or change followed by a number;
- p-value: `p < 0.05`, `p=0.04`.

`precision_judgment`:

| Condition | Judgment |
|---|---|
| sample ≥ 100 and effect and 95% CI | `adequate` |
| sample and (effect or CI) | `limited` |
| sample only, ≥ 100 | `limited` |
| sample only, < 100 | `very_limited` |
| effect or CI without sample | `limited` |
| p-value only | `very_limited` |
| none | `not_reported` |

No power calculation, no CI conversion, no p-value recomputation, no
significance claim beyond what is quoted.

## 9. Applicability

| Directness | Setting | Applicability |
|---|---|---|
| direct | match/unknown | high |
| partial | any | moderate |
| indirect | any | low |
| unknown | any | unknown |

The rationale is written out. Applicability is about the study's fit to the
question, not about journal prestige or geography.

## 10. Overall confidence

`overall_confidence` is confidence in **this appraisal given the available
text**, not a GRADE certainty rating and not the probability that the effect is
true. It is derived deterministically:

```
if design == unknown:                                  low
elif >= 2 high-risk domains:                           very_low
elif 1 high-risk domain:                               low
elif not full_text_available:                          low
elif directness in (indirect, unknown):                low
elif precision in (not_reported, very_limited):        low
elif >= 3 not_reported domains:                        low
elif some_concerns or directness == partial
     or precision == limited or reporting < 0.75:      moderate
else:                                                  high
```

`overall_risk_of_bias` is derived separately:

- `high` if any domain is `high`;
- `some_concerns` if any `some_concerns` or at least two `not_reported`;
- `low` if no high/some and at most one `not_reported`;
- `unassessed` if all domains are `not_reported` or there are no domains.

The rule trace is emitted in `confidence_rationale` and is reproducible.

## 11. Optional agent judgments

`--judgments PATH` accepts:

```json
{"studies": {"s1": {
  "design": "rct",
  "domains": {
    "randomization_process": {
      "judgment": "low",
      "quote": "randomly assigned using a computer-generated sequence",
      "section": "Methods",
      "offset": 123,
      "rationale": "explicit sequence generation"
    }
  },
  "overall_confidence": "high",
  "notes": "..."
}}}
```

Rules:

- `judgment` must be one of the five labels.
- A non-`not_reported` judgment requires a verbatim quote; it is rejected if
  the quote is not found in the study text.
- The heuristic judgment is kept when an override is invalid.
- Applied overrides set `rule_id=AGENT` and `appraisal_mode=mixed`; the count is
  reported and the override is disclosed in `uncertainty`.
- An agent cannot add a numeric score or impact factor.

## 12. Determinism and validation

- Study order follows input order; domain order follows the rubric; evidence
  quotes use the first matching sentence.
- Two runs on the same input produce identical study arrays and counts.
- `validate.py` re-reads the input, rebuilds each study's normalised text,
  verifies every quote and offset, checks low/high evidence, list disjointness,
  reporting arithmetic, domain counts, contract equality, and source/artifact
  SHA-256.
- Exit 1 means structural errors; warnings do not fail.

## 13. Explicit non-goals

- No numeric quality score, composite score, star rating, or impact factor.
- No journal-level or author-level metric.
- No meta-analysis, GRADE certainty table, or clinical recommendation.
- No full-text retrieval; the package appraises supplied text only.
- No inference that a missing item means the study did it badly.

## 14. Residual risks

- Cue-based reading can miss implicit or negated methods not covered by the
  negation guard.
- An abstract can mention a method without the detail needed for `low`; the
  resulting `some_concerns` is intentional.
- Lexical PICO matching misses synonyms and translations.
- Reporting completeness is sensitive to checklist scope and should not be
  compared across different rubrics.
- The rubric is generic; a specialist review may need additional domains, which
  should be added as a new rubric version, not by patching individual results.
