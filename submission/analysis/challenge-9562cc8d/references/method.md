# Method — semantic figure building

## 1. Role detection

The planner resolves columns by explicit brief first, then by name hints and
type:

| Role | Hints | Type requirement |
|---|---|---|
| x | `time`, `day`, `dose`, `group`, `condition` | numeric, date, or categorical |
| y | `value`, `response`, `yield`, `score`, `measurement` | numeric |
| group | `group`, `treatment`, `arm`, `site`, `batch` | categorical |
| panel | `panel`, `facet`, `site` | categorical, ≤6 levels |

If no y is numeric, the Skill stops and reports a table inventory; it does not
draw a chart from an arbitrary column.

## 2. Chart selection

| Question | Default | Rejected |
|---|---|---|
| distribution | box + individual points (n≤30) or violin | pie, 3-D |
| mean comparison | dot/bar with 95% CI | pie, truncated bar baseline |
| trend over ordered x | line; individual points if n<3 per x | line for unordered categories |
| association | scatter (+ trend line only if stated) | dual y-axis without justification |
| composition | stacked bar | pie unless parts sum to a whole and ≤5 slices |
| matrix | heatmap with colour bar | 3-D surface |

The requested chart is recorded in `chart_spec.json` under `requested_chart`;
if it is rejected, `rejected` contains the reason and the alternative used.

## 3. Summary statistics

For each group/panel:

- n, mean, SD, SE, median, Q1, Q3;
- 95% CI of the mean: `mean ± t(0.975, n-1) * SD/sqrt(n)`, or normal
  approximation when scipy is unavailable;
- if n=1: point only, no interval.

`data_used.csv` contains the raw plotted rows **and** the derived summary rows,
with a `row_type` column (`raw`, `summary`) and the formula used.

## 4. Colour accessibility

Default Okabe-Ito palette:

```
#000000 #E69F00 #56B4E9 #009E73 #F0E442 #0072B2 #D55E00 #CC79A7
```

Checks:

1. simulate deuteranopia with the Brettel/Viénot matrix;
2. convert sRGB → XYZ → CIELAB (D65);
3. compute ΔE76 between every adjacent pair;
4. compute grayscale luminance;
5. require `ΔE ≥ 20` and luminance difference ≥ 0.08 for adjacent colours
   (the exact thresholds are recorded in `palette_check.json`).

If a check fails, the next palette or a shape/linestyle mapping is used and the
failure is retained in the JSON.

## 5. Drawing

- Matplotlib with `Agg`; `svg.fonttype="none"` so text stays editable.
- Axis labels: `f"{label} ({unit})"`; `unit unknown` when missing.
- Tick labels for categorical groups include `n=...`.
- Error bars: 95% CI by default for mean comparisons; caption says so.
- Panel labels A/B/C in the top-left of each panel.
- No chartjunk; thin spines; direct labels where possible.

## 6. Caption

Template:

> **Figure.** {what} in {n} {unit}. {mark} shows {summary}; error bars are
> {uncertainty}. n = {n_total} ({n_per_group}). {pattern sentence, no causal
> language}.

The caption is generated from `chart_spec.json` and `data_used.csv`, not written
by hand.

## 7. Determinism

No random jitter unless `jitter: true` is set; then the seed is fixed and stored
in `chart_spec.json`. The same input and brief produce byte-identical CSV/JSON
and visually identical SVG (font substitution can change text metrics).
