# Research-quality appraisal Skill

`challenge-bace1c46` — 文献研究质量评估 / Research Quality Assessment of
Literature.

Appraises one or more studies with a transparent, design-specific rubric:
risk-of-bias domains, reporting completeness, directness, precision and
applicability. Every judgment is anchored to a verbatim quote; `not_reported`
is kept separate from `high` risk; no numeric quality score or impact factor is
invented.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
python scripts/selftest.py
```

Optional agent overrides (each non-`not_reported` judgment needs a verbatim
quote):

```bash
python scripts/run.py --input /input/case.json --task /input/task.md \
  --out /app/output --judgments /input/judgments.json
```

Synthetic example:

```bash
python scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/quality_mini
python scripts/validate.py --input examples/mini_case.json --result /tmp/quality_mini/result.json
```

## Outputs

| File | Content |
|---|---|
| `result.json` | design, domain judgments, evidence, reporting, directness, precision, applicability, confidence, counts, contract echo |
| `appraisal.csv` | long table of domains, reporting items, summaries and quotes |
| `appraisal.md` | per-study tables and limits |
| `validation.json` | optional validator report |

## Guarantees

- **Design-specific domains.** RCT, cohort, case-control, cross-sectional,
  systematic review, diagnostic, preclinical animal, in vitro, qualitative,
  modelling, case report, protocol and generic rubrics.
- **No absence-to-high leap.** `not_reported` requires no quote and never
  becomes `high`; `high` requires explicit negative evidence.
- **Evidence anchors.** `quote` + `section` + `offset`; the validator re-reads
  the text and rejects non-verbatim quotes.
- **Descriptive reporting.** `reporting_completeness` is a checklist coverage
  ratio, not a quality score.
- **Explicit confidence rule.** Overall confidence is derived from design, high
  domains, text availability, directness, precision and reporting; the trace is
  emitted.
- **No invented metrics.** `numeric_quality_score` and `impact_factor` are
  always `null`.
- **Optional agent stage.** Overrides are quote-checked and disclosed.

## Dependencies

Python 3.10+, standard library only. PDF text extraction is optional and needs
`pypdf`; without it the study is treated as abstract-only/unreadable with a
warning.

## Limits

- Cue-based appraisal cannot replace domain expertise or peer review.
- An abstract cannot support a full risk-of-bias assessment.
- `not_reported` is an evidence gap, not proof of low or high risk.
- Lexical PICO matching misses synonyms and translations.
- No GRADE certainty table, meta-analysis, clinical recommendation, quality
  score or impact factor.

## Tests

`scripts/selftest.py` covers a well-reported RCT, a cohort with 30% missing data
and no pre-registration, an abstract-only RCT, and a systematic review; checks
evidence anchors, the NR/high separation, optional agent overrides (valid and
invalid quotes), determinism, empty/missing input and `validate.py`. Current
status: `SELF-TEST PASS`.

## Maintenance

- Bump `VERSION` when rules or rubrics change.
- Keep `references/method.md` and `references/output-contract.md` normative.
- Run `selftest.py` before submission.
- The package is self-contained and imports nothing from other challenges.
- Never add credentials, live endpoints, numeric quality scores or impact
  factors.
