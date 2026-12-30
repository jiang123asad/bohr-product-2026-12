# Expected result — synthetic figure fixture

Engineering test only; not a scientific result.

## Fixtures

- `examples/mini_case.json` — 2-panel request (bar with 95% CI; line with
  individual points), 30 input rows with 2 missing values (rows 7 and 25),
  1 outlier candidate (row 18, DrugA, 45.0 mg/L).
- `examples/mini_viz.csv` — synthetic measurements with group, site/time, sex and
  weight columns.
- `examples/mini_pie_case.json` — requests a pie chart for a group comparison.

## Reproduce

```bash
python -X utf8 scripts/run.py --input examples/mini_case.json --out /tmp/viz_demo
python -X utf8 scripts/validate.py --input examples/mini_case.json \
  --result /tmp/viz_demo/result.json --out /tmp/viz_demo
python -X utf8 scripts/audit.py --input examples/mini_case.json --out /tmp/viz_demo
python -X utf8 scripts/selftest.py
```

The last command prints one `PASS`/`FAIL` line per expectation and ends with
`SELF-TEST PASS` (exit code 0).

## Expected output

| Item | Expected |
|---|---|
| status | `ok` |
| panels | 2 (`(A) bar`, `(B) line`) |
| rows plotted | 56 (28 complete rows x 2 panels) across 30 input rows |
| excluded rows | 2 per panel, rows 7 and 25 (`response:declared`) |
| outlier candidate | row 18, DrugA, 45.0 mg/L (Tukey fences 14.4–15.8); retained and plotted |
| SVG text | at least one `<text>` node; `(A)` and `(B)` labels; legend or ticks with `n=` |
| SVG images | 0 `<image>` nodes |
| caption | contains `n=`, `95% CI`, `mg/L`, `Source:`; no mis-decoded characters |
| palette | pass (ΔE ≥ 10 and luminance ≥ 0.03) |
| PNG | `pHYs` chunk reports 300 dpi |
| PDF | `%PDF-`, `/FontFile` present, no `/Subtype /Image` |
| pie request | rejected with a reason; bar alternative drawn |
| validate.py | `ok: true`, 0 errors |
| audit.py | `ok: true`, 0 errors, 0 warnings; 90+ checks |

## Expected files

`figure.svg`, `figure.png`, `figure.pdf`, `caption.md`, `chart_spec.json`,
`data_used.csv`, `palette_check.json`, `audit.json`, `result.json`.

## Expected `chart_spec.json` (shape)

```json
{
  "figure": {"width_mm": 170.0, "height_mm": 70.0, "dpi_png": 300,
             "svg_text_editable": true, "font_family": ["DejaVu Sans", "Arial"],
             "stem": "figure", "panel_labels_in_figure": true},
  "source": {"file": "mini_viz.csv", "table": "mini_viz",
             "columns": ["treatment", "response", "time_h", "sex", "weight_kg"],
             "rows_input": 30, "sha256": "..."},
  "panels": [
    {"panel": "A", "chart": "bar",
     "mapping": {"x": "treatment", "y": "response", "group": "treatment"},
     "n": 28, "missing": 2,
     "groups": [{"group": "Control", "n": 9, "mean": 10.08},
                {"group": "DrugA", "n": 10, "mean": 18.07, "max": 45.0},
                {"group": "DrugB", "n": 9, "mean": 9.12}],
     "outliers": [{"group": "DrugA", "source_row": 18, "value": 45.0}]},
    {"panel": "B", "chart": "line", "n": 28, "missing": 2,
     "groups": [{"group": "Control", "n_total": 9, "intervals": "mean with 95% CI (t-based); omitted where n<3, individual points shown"}]}
  ],
  "anomalies": [{"kind": "outlier_candidate", "panel": "A", "source_row": 18, "value": 45.0},
                {"kind": "excluded_rows", "panel": "A", "count": 2, "source_rows": [7, 25]}],
  "statistical_encoding": {"error_bars": {"A": "mean with 95% CI (t-based)",
                                          "B": "mean with 95% CI (t-based); omitted where n<3, individual points shown"}}
}
```

## Expected `audit.json` (shape)

- `ok: true`, `errors: []`, `warnings: []`;
- `contract.items[]` all `ok: true` for `figures`, `chart_spec`, `caption`,
  `palette_check`, `counts`;
- `panels[]` has two entries, each with `data_used.rows = 28`, a `source_row_span`,
  `caption_paragraph` 1 or 2 and an `svg_label` starting `(A)` / `(B)`;
- `exports.png.dpi = 300`, `exports.svg.image_count = 0`,
  `exports.pdf.font_embedded = true`;
- `anomalies.outliers` has two entries (panel A and B, row 18).

The exact colours and geometry depend on the fixture; the self-test asserts the
panel/row counts, panel letters, editable-text and vector properties, caption
contents, palette pass, outlier flag, audit contract checklist and pie rejection,
not a particular scientific pattern. A deliberately tampered `data_used.csv` must
make `audit_run` fail on `panel:A:source-rows`.
