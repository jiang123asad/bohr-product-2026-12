# Expected result — synthetic figure fixture

Engineering test only; not a scientific result.

## Fixtures

- `examples/mini_case.json` — 2-panel request (bar with 95% CI; line with
  individual points), 30 input rows with 2 missing values (source rows 7 and 25).
- `examples/mini_viz.csv` — synthetic measurements with treatment, response,
  time, sex and weight columns.
- `examples/mini_pie_case.json` — requests a pie chart for a group comparison.

## Expected output

| Item | Expected |
|---|---|
| status | `ok` |
| panels | 2 (`(A)` bar, `(B)` line) |
| rows plotted | 56 (28 complete rows × 2 panels) |
| SVG text | at least one `<text>` node; `(A)`/`(B)` panel titles; `n=` in labels |
| SVG images | 0 `<image>` nodes |
| caption | contains `n=`, `95% CI`, `mg/L`, `Source:`, `Okabe-Ito` |
| palette | pass (ΔE ≥ 10 and luminance ≥ 0.03) |
| pie request | rejected with a reason; bar alternative drawn |
| PNG | 300 dpi |
| PDF | vector |
| validate.py | `ok: true`, 0 errors |

## Expected files

`figure.svg`, `figure.png`, `figure.pdf`, `caption.md`, `chart_spec.json`,
`data_used.csv`, `palette_check.json`, `result.json`.

## Expected `chart_spec.json` (shape)

```json
{
  "figure": {"width_mm": 170.0, "height_mm": 70.0, "dpi_png": 300,
             "svg_text_editable": true, "font_family": ["DejaVu Sans", "Arial"]},
  "panels": [
    {"panel": "A", "chart": "bar",
     "mapping": {"x": "treatment", "y": "response", "group": "treatment"},
     "n": 28, "missing": 2,
     "groups": [{"group": "Control", "n": 9, "mean": 10.08},
                {"group": "DrugA", "n": 10, "mean": 18.07},
                {"group": "DrugB", "n": 9, "mean": 9.12}],
     "bins": null, "chart_switch_reason": null,
     "spec": {"chart": "bar", "x": "treatment", "y": "response",
              "group": "treatment", "error": "ci", "unit": "mg/L"}},
    {"panel": "B", "chart": "line",
     "mapping": {"x": "time_h", "y": "response", "group": "treatment"},
     "n": 28, "missing": 2,
     "groups": [{"group": "Control", "n_total": 9,
                 "intervals": "mean with 95% CI (t-based); omitted where n<3, individual points shown"}],
     "bins": null, "chart_switch_reason": null,
     "spec": {"chart": "line", "x": "time_h", "y": "response",
              "group": "treatment", "error": "ci", "unit": "mg/L"}}
  ],
  "palette_check": {"pass": true},
  "statistical_encoding": {
    "error_bars": {"A": "mean with 95% CI (t-based)",
                   "B": "mean with 95% CI (t-based); omitted where n<3, individual points shown"},
    "n": {"A": 28, "B": 28},
    "missing_excluded": {"A": 2, "B": 2},
    "tests": {"A": {}, "B": {}}
  }
}
```

The exact colours and geometry depend on the fixture; the self-test asserts the
panel/row counts, editable-text property, caption contents, palette pass and pie
rejection, not a particular scientific pattern.
