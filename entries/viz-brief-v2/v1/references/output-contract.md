# Output contract — semantic figure builder

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`, `contract_compliance`,
`duplicate_rows` and `roles`. Recognized contract keys are aliased at the top
level (the same values are also stored under `figures`, `chart_spec`,
`palette_check`, `caption`, `counts`); unknown keys are `null`.

## `figure.svg`

- Text remains `<text>` (`svg.fonttype="none"`).
- No `<image>` element; no base64 raster. Heatmap cells and colour bars are
  vector patches (`pcolormesh`, colour-bar rasterisation disabled).
- Colours are the palette values from `palette_check.json`.
- Multi-panel figures carry `(A)`, `(B)`, ... at the start of each panel title;
  each panel has axis labels with units when a unit is known.

## `figure.png` / `figure.pdf`

- PNG: 300 dpi, white background, same canvas as the SVG.
- PDF: vector, embedded fonts as text where the backend allows.

## `caption.md`

One caption containing, per panel:

- what is plotted, the unit (when known) and the mark/encoding;
- the error definition (for example `mean with 95% CI (t-based)`, `mean ± SD`,
  or `no error bars`);
- per-group n;
- `Complete rows used: n=...; excluded for missing/invalid values: ...`;
- a closing `Source: ...` line naming the source file/table and the palette.

## `chart_spec.json`

```json
{
  "figure": {"width_mm": 170.0, "height_mm": 70.0, "dpi_png": 300,
             "svg_text_editable": true, "font_family": ["DejaVu Sans", "Arial"]},
  "panels": [{
    "panel": "A",
    "chart": "bar",
    "mapping": {"x": "treatment", "y": "response", "group": "treatment"},
    "n": 28,
    "missing": 2,
    "groups": [{"group": "Control", "n": 9, "mean": 10.08, "sd": 0.23,
                "ci_low": 9.90, "ci_high": 10.26, "error_low": 9.90,
                "error_high": 10.26, "error_label": "mean with 95% CI (t-based)"}],
    "bins": null,
    "chart_switch_reason": null,
    "spec": {"chart": "bar", "x": "treatment", "y": "response",
             "group": "treatment", "error": "ci", "unit": "mg/L"}
  }],
  "palette_check": {"pass": true},
  "statistical_encoding": {
    "error_bars": {"A": "mean with 95% CI (t-based)"},
    "n": {"A": 28},
    "missing_excluded": {"A": 2},
    "tests": {"A": {}}
  }
}
```

Chart-specific keys: line panels carry `groups[].points[]` (`x`, `mean`, `n`,
`ci_low`, `ci_high`) and `groups[].intervals`; stacked bars carry `counts`,
`x_levels`, `group_levels`; heatmaps carry `variables`, `matrix`, `n_matrix`;
histograms carry `bins` and `median`. For a comparison chart (bar/dot/box/
violin) requested without a group column, the categorical x column is reused as
the group and `mapping.group` records it. A requested pie chart is converted to
a bar or stacked bar; `chart_switch_reason` is stored on the panel and
`requested_chart` / `chart_switch_reason` are stored on the matching
`result.json:figures[]` entry.

## `data_used.csv`

One row per plotted observation: `panel`, `chart`, `x`, `y`, `group`,
`source_row` (the 1-based source table row number). Summaries are written to
`chart_spec.json` (`panels[].groups[]`), not as extra CSV rows; the file
contains exactly the rows that feed the marks.

## `palette_check.json`

```json
{
  "palette": ["#0072B2", "#D55E00", "#009E73"],
  "deuteranopia_simulated": ["#..."],
  "min_deuteranopia_delta_e": 26.54,
  "min_grayscale_luminance_difference": 0.0354,
  "delta_e_threshold": 10.0,
  "luminance_threshold": 0.03,
  "pass": true
}
```

## `result.json` counts

`panels`, `rendered`, `rows_used`, `missing_excluded`, `input_rows`,
`categories`.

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
