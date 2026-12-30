# Output contract — semantic figure builder

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`. Recognized contract keys
are aliased at the top level; unknown keys are `null`.

## `figure.svg`

- Text remains `<text>` (`svg.fonttype="none"`).
- No `<image>` element; no base64 raster.
- Colours are the palette values from `palette_check.json`.
- Each panel has a group label (A/B/C) and axis labels with units.

## `figure.png` / `figure.pdf`

- PNG: 300 dpi, white background, same canvas as SVG.
- PDF: vector, embedded fonts as text where the backend allows.

## `caption.md`

One caption containing:

- what is plotted and the total n;
- the mark/encoding and the uncertainty definition;
- per-group n;
- one pattern sentence without causal language.

## `chart_spec.json`

```json
{
  "question": "comparison",
  "chart": "bar",
  "requested_chart": "pie",
  "rejected": [{"chart": "pie", "reason": "parts do not sum to a meaningful whole"}],
  "x": "treatment",
  "y": "yield",
  "group": "site",
  "panel": null,
  "unit": "g/plant",
  "uncertainty": "95% CI",
  "n_total": 56,
  "n_per_group": {"control": 20, "treated": 36},
  "palette": "okabe_ito",
  "palette_check": "pass",
  "panels": [{"panel": "A", "chart": "bar"}, {"panel": "B", "chart": "line"}],
  "transforms": [{"column": "yield", "action": "mean and 95% CI by treatment"}],
  "seed": null
}
```

## `data_used.csv`

`row_type` is `raw` or `summary`. Raw rows carry the original x/y/group values;
summary rows carry `n`, `mean`, `sd`, `se`, `ci_low`, `ci_high`, `median`, `q1`,
`q3`. The file contains exactly the rows that feed the marks, so the figure can
be reconstructed.

## `palette_check.json`

```json
{
  "palette": "okabe_ito",
  "colours": ["#000000", "#E69F00", "..."],
  "deuteranopia": {"simulated": ["#..."], "min_delta_e": 23.4},
  "grayscale": {"min_luminance_difference": 0.11},
  "thresholds": {"delta_e": 20, "luminance": 0.08},
  "passed": true,
  "fallback_used": false
}
```

## `result.json` counts

`rows_input`, `rows_plotted`, `panels`, `groups`, `rejected_charts`,
`palette_passed`, `svg_text_nodes`, `svg_image_nodes`, `png_dpi`.

## Status semantics

- `ok`: figure written, palette checked, caption present.
- `partial`: specification/caption written but the figure could not be rendered,
  or a requested chart was rejected and the alternative is documented.
- `empty`: no table.
- `error`: unreadable case.

## Reproducibility

The same data and `chart_spec.json` reproduce the same `data_used.csv` and SVG
structure. Font substitution may change text width; the specification records the
requested font and the fallback.
