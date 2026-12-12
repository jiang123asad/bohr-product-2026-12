# Research PDF structure parser

A self-contained Skill that converts a research PDF into an anchored document
model: sections, paragraphs, captions, tables, equations, figures, references
and page/bbox anchors, plus a parse-confidence report. Submission for
`product-arena-08-3027d350` (Bohr Product 2026-12, Reading 01).

## Quick start

Requirements: Python 3.10+. Preferred PDF backend: PyMuPDF; fallbacks: pypdf,
then Poppler `pdftotext`. Standard library alone handles supplied text.

```bash
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
```

`run.py` writes a complete `result.json` even if the PDF is encrypted, blank or
scanned. It never invents body text.

## What it does

1. Discovers the PDF(s) from many case shapes (`pdf`, `pdfs`, `documents`,
   `files`, `materials`, ...), or parses all PDFs under `/input`.
2. Extracts per-page text, lines, spans, font sizes, bold flags and bboxes with
   PyMuPDF; falls back to pypdf or `pdftotext -layout`.
3. Removes repeated headers, footers and page numbers into `page_furniture`.
4. Restores reading order: full-width blocks split bands, columns are clustered
   by left edge and read left-to-right, blocks top-to-bottom.
5. Detects headings and builds a hierarchical section tree.
6. Splits paragraphs on line gaps and indentation, joining hyphenated line
   endings.
7. Finds captions and associates them with raster/vector figure regions or
   tables.
8. Extracts table rows/cells with PyMuPDF's table finder, with a conservative
   ruled-line fallback.
9. Identifies display equations and equation numbers as anchored text (no
   invented LaTeX).
10. Parses the reference list, preserving the printed entry verbatim.
11. Scores parse confidence from text density, anchor coverage, structure,
    reading-order ambiguity and character cleanliness.
12. Writes `document.md`, `document.json`, `tables.json`, `references.json`,
    `confidence.json`, `paragraphs.csv` and `result.json`.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | triggers, inputs/outputs, workflow, rubric, failure handling, limits |
| `scripts/run.py` | parser and artifact writer |
| `scripts/validate.py` | independent coverage/anchor/contract/hash checks |
| `scripts/selftest.py` | synthetic end-to-end test; generates a two-column PDF |
| `scripts/reading_common.py` | PDF backends, ordering, IO and validation helpers |
| `references/method.md` | detailed reading-order and structure rules |
| `references/output-contract.md` | output fields and invariants |
| `references/failure-modes.md` | scan/encrypted/empty/partial handling |
| `examples/mini_case.json` | synthetic text-only example |
| `examples/expected.md` | expected example output, clearly marked |

## Self-check

```bash
python scripts/selftest.py
```

Expected: `SELF-TEST PASS`. The test creates a 3-page, two-column synthetic PDF
at runtime, checks section/caption/table/equation/reference coverage, anchors,
header/footer exclusion, determinism, the blank-PDF branch and the supplied-text
fallback branch.

## Scope and limits

- No OCR. A scan without a text layer yields `ocr_required`, not guessed text.
- Equations are structural text anchors; `latex` stays `null` unless present in
  the source.
- Borderless or nested tables may be missed; structure confidence is reported.
- Reading order is heuristic and can fail on rotated text, sidebars and nested
  columns.
- Confidence is an internal consistency score, not a validated word accuracy.
- No network access, no credentials, no external services.

## Maintenance

- Version 1.0.0.
- To add a heading name, edit `HEADING_NAMES` in `scripts/run.py`.
- To change column detection, edit `_cluster_columns` in
  `scripts/reading_common.py`; rerun `selftest.py`.
- To change confidence weights, edit `_confidence` in `scripts/run.py` and
  update `references/method.md`.
- Keep the package under 50 UTF-8 files, 500 KB each, 2 MB total, no symlinks.

## License

Text and code are provided for this challenge submission. Add a project-level
license before public redistribution if the host repository requires one.
