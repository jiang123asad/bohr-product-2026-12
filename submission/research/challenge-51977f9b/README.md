# Snapshot systematic review — Skill package

`challenge-51977f9b`, Bohr Product 2026-12, Deep research track.

## What it does

Given a review question, eligibility criteria and a finite record snapshot, the
Skill:

1. writes a protocol with clause-level criteria and a supplied search log;
2. deduplicates by DOI/title+year;
3. screens title/abstract and full text, with a reason and locator per record;
4. reconciles a PRISMA-like flow (`identified`, `screened`, `fulltext_assessed`);
5. extracts one row per included study;
6. appraises six risk-of-bias domains with evidence locators;
7. synthesises a vote count, explicitly not a meta-analysis.

It never claims a live search or dual human screening.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `review_question`
- `criteria.include` / `criteria.exclude` clauses with `terms`, `min_year`,
  `languages`
- `records[]` with title/abstract/year/doi/design/fulltext flags and optional
  full text
- optional `search_log`, `snapshot_date`, `output_contract`

## Outputs

`result.json`, `protocol.md`, `protocol.json`, `search_log.csv`,
`screening.csv`, `prisma_flow.json`, `extraction.csv`, `risk_of_bias.csv`,
`synthesis.md`; `validation.json` after validation.

## Dependencies

Python 3.10+, standard library. `pypdf` optional for PDF full text; unavailable
PDFs become `fulltext_not_available`, not silent includes.

## Limits

- Finite snapshot; no live search, no exhaustive retrieval.
- Rule-based screening; supplied labels are not a second human reviewer.
- No meta-analysis, pooled effect, heterogeneity or GRADE.
- Risk of bias is a text-cue appraisal, not a full domain instrument.
- English/Chinese term matching; other languages need case-specific terms.
- No network, credentials or official score.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Run `scripts/selftest.py` after changing criteria logic, dedup, flow or RoB cues.

## Synthetic example

`examples/mini_case.json` is invented. It is **not** a formal case answer. See
`examples/expected.md`.

Version 1.0.0.
