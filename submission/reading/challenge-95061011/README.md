# Multi-paper comparison matrix

A source-anchored comparison and synthesis Skill for research papers. Every
matrix cell keeps an exact `source_document_id`, `paragraph_id`, quote and page
anchor; comparability is tested before any quantitative claim; source findings
and synthesis inference are separate arrays.

Submission for `challenge-95061011` (Bohr Product 2026-12, multi-paper synthesis).

## Quick start

```bash
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work --stage prepare
# optional: edit /app/work/matrix_overrides.json
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work --stage finalize
python scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
```

Requirements: Python 3.10+. Optional PyMuPDF/pypdf/poppler for PDFs; JSON,
Markdown and text corpora use the standard library.

## What it does

1. Reads `/input/comparison-workorder.json` (or the single case JSON) and every
   declared corpus document; falls back to PDFs/text under `/input`.
2. Assigns document ids and paragraph ids (`P001...`), preserving supplied ids
   and page/bbox locators.
3. Extracts 13 default fields per document by keyword-scored sentences:
   question, population/material, material, method, sample size, task, metric,
   units, outcome, effect, limitations, pollutant, budget.
4. Applies optional agent overrides only when the quote occurs verbatim in the
   declared paragraph; rejects everything else.
5. Tests every document pair on task, metric, units, material, pollutant and
   budget: `same` / `compatible` / `different` / `unknown`.
6. Builds agreements/conflicts per metric; keeps conflicts; does **not** pool
   unlike datasets, dyes or effect definitions.
7. Emits synthesized inferences only with `inference: true` and `based_on`
   document/field premises.
8. Reports coverage and selection limits.

## Outputs

`result.json`, `comparison-matrix.csv`, `comparison-matrix.md`,
`evidence-cards.md`, `comparability.json`, `coverage.json`, `synthesis.md`.

## Status rules

- `empty`: no corpus documents.
- `partial`: single document (a one-column matrix is not a review), or core
  comparability fields largely unreported.
- `ok`: >= 2 documents and a constructed matrix. `ok` allows conflicts; it does
  not mean the papers agree.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | triggers, workflow, method, status rules |
| `scripts/run.py` | extraction, matrix, comparability, agreements, artifacts |
| `scripts/validate.py` | independent locator/quote/comparability checks |
| `scripts/selftest.py` | synthetic 3-doc + single + empty test |
| `scripts/reading_common.py` | shared IO/PDF/validation helpers |
| `references/method.md` | field extraction, comparability, synthesis rules |
| `references/output-contract.md` | result schema |
| `references/failure-modes.md` | missing cells, unlike datasets, single paper |
| `examples/mini_workorder.json` | synthetic 2-document workorder |
| `examples/expected.md` | expected synthetic output |

## Self-check

```bash
python scripts/selftest.py
```

Expected: `SELF-TEST PASS`. The test builds three synthetic documents: D1/D2 are
comparable adsorption papers with opposite directions, D3 uses a different task,
material and pollutant. It checks 3 documents, 3 pairs, one comparable pair,
one conflict, `pooling: not_attempted`, tagged inferences, single-paper
`partial`, empty `empty`, and `validate.py` exit 0.

## Limits

- Keyword/sentence extraction, not semantic parsing; quotes make errors visible.
- Comparability is string-based; synonyms may be marked different.
- No unit conversion, effect-size harmonization, meta-analysis, risk-of-bias or
  causal attribution.
- Only supplied documents are covered; this is not a systematic review.
- Unreported is `null`, never zero.

## Maintenance

Version 1.0.0. Add fields in `DEFAULT_FIELDS` and `FIELD_KEYWORDS`; add a
comparability dimension in `comparability()` and the validator; keep the
"quote must be verbatim" rule. Re-run `selftest.py`.

No credentials, no network access, no author-specific files.
