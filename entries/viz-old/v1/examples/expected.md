# Expected result — synthetic figure fixture

Engineering test only; not a scientific result.

## Fixtures

- `examples/mini_case.json` — 2-panel request (bar with 95% CI; line with
  individual points), 28 plotted rows.
- `examples/mini_viz.csv` — synthetic measurements with group, site, time.
- `examples/mini_pie_case.json` — requests a pie chart for a group comparison.

## Expected output

| Item | Expected |
|---|---|
| panels | 2 |
| rows plotted | 28 |
| SVG text | at least one `<text>` node |
| SVG images | 0 `<image>` nodes |
| caption | contains n, 95% CI and unit |
| palette | pass (ΔE and luminance) |
| pie request | rejected with a reason; alternative chart drawn |
| PNG | 300 dpi |
| PDF | vector |

## Expected files

`figure.svg`, `figure.png`, `figure.pdf`, `caption.md`, `chart_spec.json`,
`data_used.csv`, `palette_check.json`, `result.json`.

## Expected `chart_spec.json` (shape)

```json
{
  "question": "comparison",
  "chart": "bar",
  "requested_chart": null,
  "rejected": [],
  "x": "treatment",
  "y": "value",
  "group": "site",
  "unit": "mg/L",
  "uncertainty": "95% CI",
  "n_total": 28,
  "palette": "okabe_ito",
  "palette_check": "pass",
  "panels": [{"panel": "A", "chart": "bar"}, {"panel": "B", "chart": "line"}]
}
```

The exact colours and geometry depend on the fixture; the self-test asserts the
panel/row counts, editable-text property, caption contents, palette pass and pie
rejection, not a particular scientific pattern.
