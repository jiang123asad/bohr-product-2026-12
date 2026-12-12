# Citation and fact check — Skill package

`challenge-cbe96f01`, Bohr Product 2026-12, Academic review track.

## What it does

Given a manuscript and a supplied reference set, the Skill:

1. extracts cited claims (or uses supplied claims);
2. resolves numeric, key and author-year markers;
3. searches the cited source for a verbatim supporting or contradicting passage;
4. returns `supported`, `partially_supported`, `contradicted`, `not_found` or
   `unverifiable` with a quote and locator where applicable;
5. reports dangling citations, uncited references, duplicate references and
   retractions.

Titles never support a claim; retracted references are never used as support.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `manuscript` with text/sections/path and optional claims
- `references[]` with index/id/title/abstract/fulltext/path/doi/retracted
- optional `output_contract`

## Outputs

`result.json`, `citation_report.md`, `claims.csv`, `references.csv`,
`summary.json`; `validation.json` after validation.

## Dependencies

Python 3.10+, standard library. `pypdf` optional for PDFs; DOCX via zip XML.
No network.

## Limits

- Supplied manuscript and references only; no live search.
- Lexical coverage and cue-based direction, not semantic entailment.
- Abstract-level support is weaker and labelled.
- No plagiarism, image or statistical-integrity check.
- Retraction flags depend on supplied metadata.
- No official score.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Run `scripts/selftest.py` after changing status thresholds, marker parsing or
  quote verification.

## Synthetic example

`examples/mini_case.json` and `examples/fixtures/` are invented. They are **not**
a formal case answer. See `examples/expected.md`.

Version 1.0.0.
