# Scientific figure interpreter

A Skill that reads a real figure image (or a rendered PDF page) into panels,
plot frames, colour series, caption-bound statistics and an explicit
visible/reported/inferred record. It never invents data points.

Submission for `challenge-f35e4ca5` (Bohr Product 2026-12, Reading 02).

## Quick start

Requirements: Python 3.10+; Pillow for image analysis. Optional: PyMuPDF or
Poppler (`pdftoppm`) for PDF pages, matplotlib only for the self-test fixture.

```bash
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
```

`run.py` writes a complete result even without a caption or without a
calibration. Missing labels are reported, not guessed.

## What it does

1. Discovers the figure image(s) and any PDFs/tables in `/input`.
2. Renders a PDF page when no image is supplied.
3. Measures image size, background, content bbox and ink fraction.
4. Detects panels from long thin axis spines; falls back to white gutters.
5. Measures each panel's plot frame, axis lines and saturated colour series.
6. Detects a legend colour region (legend text is not OCR'd).
7. Binds the figure caption from the case, a sidecar, or PDF text.
8. Extracts caption statistics with character spans: n, p, mean ± SD, CI,
   significance marks, test names, axis/scale/unit descriptions.
9. Separates visible / reported / inferred observations.
10. Loads and validates agent notes; rejects notes without locators or with
    unsupported data values.
11. Digitises coloured series only when a pixel-to-data calibration is declared.
12. Writes `figures.json`, `observations.json`, `panels.csv`, `tables.csv`,
    `figure-report.md` and `result.json`.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | triggers, workflow, rubric, failure handling, limits |
| `scripts/run.py` | measurement, caption binding, tables, output |
| `scripts/validate.py` | bbox/span/locator/contract/hash validator |
| `scripts/selftest.py` | synthetic two-panel end-to-end test |
| `scripts/reading_common.py` | shared IO/PDF/validation helpers |
| `references/method.md` | measurement, calibration and epistemic rules |
| `references/output-contract.md` | fields and invariants |
| `references/failure-modes.md` | no caption, no OCR, no calibration, invalid notes |
| `examples/mini_case.json` | synthetic input |
| `examples/build_fixture.py` | generates the synthetic PNG and table |
| `examples/expected.md` | expected synthetic output |

## Self-check

```bash
python scripts/selftest.py
```

Expected: `SELF-TEST PASS`. The test generates a two-panel matplotlib figure
and a CSV table, then checks panel count, colour series, caption statistics,
calibrated tracing, agent-note acceptance/rejection, the no-caption branch and
the validator.

## Scope and limits

- No OCR. Tick labels, axis titles, units and legend entries are not
  transcribed; they must come from the caption, a table, the case, or agent
  notes with locators.
- Panel detection assumes rectilinear axes; microscopy/gel/spectral images may
  be reported as one panel.
- Colour series are pixel clusters, not identified conditions.
- Calibrated traces are pixel medians; overlapping/dashed lines can mix.
- No error bars are digitised; only caption text about error is retained.
- No claim of benchmark accuracy.

## Maintenance

- Version 1.0.0.
- To change panel detection, edit `_split_panels`/`_thin_vertical`; rerun
  `selftest.py`.
- To add a caption statistic, add a pattern to `STAT_PATTERNS` and update
  `references/method.md`.
- To add a contract alias, edit `CONTRACT_ALIASES`.
- Keep the package under 50 UTF-8 files, 500 KB each, 2 MB total, no symlinks.

## License

Text and code are provided for this challenge submission. Add a project-level
license before public redistribution if required.
