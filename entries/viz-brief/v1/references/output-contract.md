# Output contract — semantic figure builder

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation` plus `anomalies`,
`degraded`, `duplicate_rows` and `audit`. Recognized contract keys are aliased at
the top level; unknown keys are `null`. `validation` mirrors the audit verdict.

## `figure.svg`

- Text remains `<text>` (`svg.fonttype="none"`).
- No `<image>` element; no base64 raster. Heatmap cells and colour bars are
  vector patches (`pcolormesh`, colour-bar rasterisation disabled).
- Colours are the palette values from `palette_check.json`.
- Multi-panel figures carry `(A)`, `(B)`, ... as the start of each panel title;
  each panel has axis labels with units.

## `figure.png` / `figure.pdf`

- PNG: 300 dpi (`pHYs` chunk ~11811 px/m), white background, same physical width
  as the SVG (checked by `audit.json`).
- PDF: `%PDF-` header, vector, TrueType fonts embedded (`/FontFile2`), no raster.

## `caption.md`

One caption containing:

- what is plotted, the unit and the total complete-row count `n=...`;
- the mark/encoding and the uncertainty definition (or `no error bars`);
- per-group n (tick labels, legend `n=...`, or listed per point);
- one pattern sentence without causal language;
- an explicit source line (`Source: ...`) and the palette name.

## `chart_spec.json`

```json
{
  "figure": {"width_mm": 170.0, "height_mm": 70.0, "dpi_png": 300,
             "svg_text_editable": true, "font_family": ["DejaVu Sans"],
             "stem": "figure", "panel_labels_in_figure": true},
  "source": {"file": "mini_viz.csv", "table": "mini_viz",
             "columns": ["treatment", "response", "time_h", "sex", "weight_kg"],
             "rows_input": 30, "sha256": "..."},
  "question": "comparison",
  "requested_chart": "pie",
  "panels": [{
    "panel": "A", "chart": "bar",
    "mapping": {"x": "treatment", "y": "response", "group": "treatment"},
    "n": 28, "missing": 2, "excluded_count": 2,
    "groups": [{"group": "Control", "n": 9, "mean": 10.08, "sd": 0.23,
                "ci_low": 9.90, "ci_high": 10.26, "error_low": 9.90,
                "error_high": 10.26, "error_label": "mean with 95% CI (t-based)"}],
    "outliers": [{"group": "DrugA", "source_row": 18, "value": 45.0,
                  "fence_low": 14.4, "fence_high": 15.8}],
    "group_source": null, "chart_switch_reason": null,
    "color_scale": null, "bins": null, "counts": null,
    "spec": {"chart": "bar", "x": "treatment", "y": "response", "error": "ci", "unit": "mg/L"}
  }],
  "palette_check": {"pass": true},
  "anomalies": [{"kind": "outlier_candidate", "panel": "A", "group": "DrugA",
                 "source_row": 18, "value": 45.0, "rule": "Tukey 1.5xIQR within group (n>=4, IQR>0)",
                 "action": "retained and plotted; not removed"}],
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
`x_levels`, `group_levels`; heatmaps carry `variables`, `matrix`, `n_matrix`,
`color_scale` (`cmap`, `vmin`, `vmax`, `label`); histograms carry `bins`,
`median`. `group_source` is set when a single categorical x column is reused as
its own group.

## `data_used.csv`

One row per plotted observation: `panel`, `chart`, `x`, `y`, `group`,
`source_row` (the source table row number). The file contains exactly the rows
that feed the marks, so the figure can be reconstructed and every point can be
matched back to its source row.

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

## `anomalies` (result.json and chart_spec.json)

| `kind` | Payload | Action recorded |
|---|---|---|
| `outlier_candidate` | `panel`, `group`, `column`, `source_row`, `value`, `fence_low`, `fence_high`, `rule` | retained and plotted, not removed |
| `excluded_rows` | `panel`, `count`, `by_reason` (e.g. `response:declared`), `source_rows` (first 20) | excluded, no imputation |
| `duplicate_rows` | `count`, `rule` | retained as supplied |

## `audit.json`

```json
{
  "ok": true, "errors": [], "warnings": [],
  "status": "ok",
  "contract": {"ok": true, "items": [{"key": "figures", "expected": "list",
               "present": true, "actual_type": "list", "non_empty": true,
               "mapped_to": "figures", "ok": true, "detail": "..."}],
               "required_fields": [{"key": "case_id", "present": true, "ok": true}]},
  "panels": [{"panel": "A", "chart": "bar", "mapping": {"x": "treatment", "y": "response", "group": "treatment"},
              "n": 28, "data_used": {"rows": 28, "source_row_span": [2, 31], "first_rows": [2, 3, 4, 5, 6]},
              "caption_paragraph": 1, "svg_label": "(A) Response by treatment",
              "source": {"file": "mini_viz.csv", "table": "mini_viz",
                         "columns": {"x": "treatment", "y": "response", "group": "treatment"}}}],
  "source": {"file": "mini_viz.csv", "table": "mini_viz"},
  "exports": {"svg": {"exists": true, "text_count": 46, "image_count": 0, "width_mm": 167.6},
              "png": {"exists": true, "width": 1980, "height": 789, "dpi": 300},
              "pdf": {"exists": true, "magic": true, "font_embedded": true, "raster_image": false}},
  "anomalies": {"outliers": ["..."], "all": ["..."], "uncertainty": [{"source": "result.uncertainty", "text": "..."}],
                "missing": []},
  "checks": [{"id": "panel:A:source-rows", "ok": true, "detail": "...", "severity": "error"}],
  "counts": {"checks": 92, "failed": 0, "errors": 0, "warnings": 0}
}
```

Checks with `severity: "error"` fail the audit (exit code 1); `warning` checks
are recorded but do not. In a partial/degraded result, unfilled contract fields
and absent `data_used.csv` are warnings, and `chart_spec.json` plus `caption.md`
must still exist.

## `result.json` counts

`panels`, `rendered`, `rows_used`, `missing_excluded`, `input_rows`,
`categories`.

## Status semantics

- `ok`: figure written, palette checked, caption present, all exports written.
- `partial`: specification/caption written but the figure could not be rendered
  or exported (with `degraded.stage` = `render` or `export`, and `missing`);
  or a requested chart was rejected and the alternative is documented.
- `empty`: no table.
- `error`: unreadable case.

## Reproducibility

The same data and `chart_spec.json` reproduce the same `data_used.csv` and SVG
structure. Font substitution may change text width; the specification records the
requested font and the fallback. `audit.py` re-runs on the written artifacts
without touching the source.
