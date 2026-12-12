# Corpus frontier and trend analysis — Skill package

`challenge-073af7d3`, Bohr Product 2026-12, Deep research track.

## What it does

Given a finite paper corpus, the Skill:

1. assigns each paper to a theme (explicit or keyword-based);
2. counts themes by year and computes early/late status
   (emerging/declining/growing/stable);
3. counts venues and methods and identifies the largest method shift;
4. selects earliest, latest and most cited representatives per theme;
5. emits corpus-scoped claims with confidence and basis;
6. flags corpus gaps without claiming field-wide absence.

Every claim is normalised to the supplied corpus and marked `field_wide: false`.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `topic`
- `papers[]` with title/abstract/year/venue/method/citations
- optional `themes[]` with id/label/keywords
- optional `output_contract`

## Outputs

`result.json`, `trends.md`, `themes.csv`, `theme_year_counts.csv`, `venues.csv`,
`methods.csv`, `representatives.csv`, `claims.csv`, `themes.json`;
`validation.json` after validation.

## Dependencies

Python 3.10+, standard library. No network, no citation database, no embeddings.

## Limits

- Corpus-scoped only; no field-wide prevalence or citation coverage.
- Keyword theme assignment, not expert taxonomy or embeddings.
- Half-split period heuristic, not change-point detection or regression.
- No forecast or causal claim.
- English/Chinese matching; other languages need case-specific themes.
- No official score.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Run `scripts/selftest.py` after changing theme scoring, period split, status
  rule or claim templates.

## Synthetic example

`examples/mini_case.json` is invented: 12 papers, 2018–2025, 3 themes. It is
**not** a formal case answer. See `examples/expected.md`.

Version 1.0.0.
