# Method — semantic figure building

## 1. Role detection

The planner resolves columns by explicit brief or case plan first
(`chart_plan/figure_plan/plot_plan/visualization_plan`, or flat `chart/x/y/
group/unit/error/title` hints). Without an explicit plan it infers column types
from the table:

| Question | Auto-selected chart |
|---|---|
| date column + numeric column | line |
| categorical column + numeric column | bar |
| two numeric columns | scatter |
| one numeric column | histogram |
| two categorical columns | stacked bar |

Task wording can indicate distribution (`histogram`) or association/trend
(`scatter`/`line` when the required column types exist). No numeric y means no
meaningful chart can be drawn; the run keeps the plan/specification and reports
`partial` instead of inventing values.

## 2. Chart selection

| Question | Default | Rejected |
|---|---|---|
| distribution | histogram or box/violin with individual points | pie, 3-D |
| mean comparison | dot/bar with 95% CI | pie, truncated bar baseline |
| trend over ordered x | line; individual points when n<3 per x | line for unordered categories |
| association | scatter (+ OLS trend line when n≥5) | dual y-axis without justification |
| composition | stacked bar | pie |
| matrix | heatmap with colour bar | 3-D surface |

A requested pie chart is rejected with a recorded reason (angle/area encodings
are hard to compare and a colour-only legend fails in grayscale) and replaced by
a bar or stacked bar. `chart_switch_reason` is recorded on the `chart_spec`
panel; `result.json:figures[]` also carries `requested_chart`.

For bar/dot/box/violin without a group column, the categorical x column is
reused as the group (`mapping.group` records it).

## 3. Summary statistics

For each group/panel:

- n, mean, SD, SE, median, Q1, Q3;
- 95% CI of the mean: `mean ± t(0.975, n-1) * SD/sqrt(n)`, or normal
  approximation when scipy is unavailable;
- if n=1: point only, no interval.

`data_used.csv` contains one row per plotted observation (`panel`, `chart`,
`x`, `y`, `group`, `source_row`). Group summaries are stored in
`chart_spec.json:panels[].groups[]` with their formula/error label.

## 4. Colour accessibility

Default Okabe-Ito palette:

```
#0072B2 #D55E00 #009E73 #CC79A7 #E69F00 #56B4E9 #F0E442 #000000
```

Checks:

1. simulate deuteranopia with the Brettel/Viénot matrix;
2. convert sRGB → XYZ → CIELAB (D65);
3. compute ΔE76 between every pair of category colours;
4. compute grayscale luminance difference between every pair;
5. require `ΔE ≥ 10` and luminance difference ≥ 0.03
   (the exact thresholds are recorded in `palette_check.json`).

If a check fails, the failure is recorded and reported in `uncertainty`; the
palette is kept explicit in `palette_check.json` so a reader can see it.

## 5. Drawing

- Matplotlib with `Agg`; `svg.fonttype="none"` so text stays editable.
- Axis labels: `f"{label} ({unit})"` when a unit is known.
- Tick labels for categorical groups include `n=...`; line legends read
  `group (n=...)`, and a single-series line prints `n = ...` in the corner.
- Error bars: 95% CI by default for mean comparisons; caption says so.
- Multi-panel figures prefix each panel title with `(A)`, `(B)`, ... so the
  letter is on the figure and in the caption.
- Bar y-limits include zero, the error bars and every overlaid observation, so
  an outlier is visible instead of clipped.
- Heatmaps use `pcolormesh` cells and a non-rasterised colour bar, keeping the
  SVG vector.
- Overlaid observations use fixed-seed jitter; no chartjunk; thin spines.

## 6. Caption

The caption is generated from the computed results, not written by hand. Each
panel paragraph states what is plotted, the unit when known, the mark/encoding
and error definition (or `no error bars`), per-group n, `Complete rows used:
n=...` and the excluded count; a closing line names the source and palette.

## 7. Determinism

The jitter seed is fixed (`SEED`), so the same input and brief produce the same
`data_used.csv`/JSON and visually identical SVG (font substitution can change
text metrics).
