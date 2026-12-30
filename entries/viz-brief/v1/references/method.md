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

When no group column is given for a comparison chart (bar/dot/box/violin), the
single categorical x column is reused as the group and `group_source` records it.
Auto-selection maps "trend / time / over time" with two numeric columns to a line
chart (x = first numeric column), otherwise category + numeric → bar, two numeric
→ scatter.

## 2. Chart selection

| Question | Default | Rejected |
|---|---|---|
| distribution | box + individual points (n≤30) or violin | pie, 3-D |
| mean comparison | dot/bar with 95% CI | pie, truncated bar baseline |
| trend over ordered x | line; individual points if n<3 per x | line for unordered categories |
| association | scatter (+ trend line only if stated) | dual y-axis without justification |
| composition | stacked bar | pie (replaced by bar/stacked bar, reason recorded) |
| matrix | heatmap with colour bar | 3-D surface |

The requested chart is recorded in `chart_spec.json` under `requested_chart`;
if it is rejected, `rejected` contains the reason and the alternative used.

## 3. Summary statistics

For each group/panel:

- n, mean, SD, SE, median, Q1, Q3;
- 95% CI of the mean: `mean ± t(0.975, n-1) * SD/sqrt(n)`, or normal
  approximation when scipy is unavailable;
- if n=1: point only, no interval.

`data_used.csv` contains the raw plotted rows with `panel`, `chart`, `x`, `y`,
`group` and `source_row` (the 1-based data-row number in the source table). The
derived summaries (`groups[]` with n, mean, SD, SE, CI, error bounds) are written
to `chart_spec.json`, and `audit.py` recomputes them from `data_used.csv` to
confirm they agree.

## 4. Colour accessibility

Default Okabe-Ito palette:

```
#000000 #E69F00 #56B4E9 #009E73 #F0E442 #0072B2 #D55E00 #CC79A7
```

Checks:

1. simulate deuteranopia with the Brettel/Viénot matrix;
2. convert sRGB → XYZ → CIELAB (D65);
3. compute ΔE76 between every pair of category colours;
4. compute grayscale luminance;
5. require `ΔE ≥ 10` and luminance difference ≥ 0.03 between every pair
   (the exact thresholds are recorded in `palette_check.json`).

If a check fails, the next palette or a shape/linestyle mapping is used and the
failure is retained in the JSON.

## 5. Drawing

- Matplotlib with `Agg`; `svg.fonttype="none"` so text stays editable.
- Axis labels: `f"{label} ({unit})"`; `unit unknown` when missing.
- Tick labels for categorical groups include `n=...`; line legends read
  `group (n=...)`; a single-series line prints `n = ...` in the corner.
- Error bars: 95% CI by default for mean comparisons; caption says so.
- Panel labels `(A)`, `(B)`, ... start each panel title when there is more than
  one panel, so the letter is on the figure and in the caption.
- Bar y-limits include the zero baseline, the error bars **and every overlaid
  observation**, so an outlier is visible instead of being clipped.
- Heatmaps use `pcolormesh` cells and a non-rasterised colour bar, keeping the
  SVG and PDF vector.
- No chartjunk; thin spines; direct labels where possible.

## 6. Caption

Template:

> **Figure.** {what} in {n} {unit}. {mark} shows {summary}; error bars are
> {uncertainty}. n = {n_total} ({n_per_group}). {pattern sentence, no causal
> language}.

The caption is generated from `chart_spec.json` and `data_used.csv`, not written
by hand. Line captions repeat the computed error definition and note where
intervals are omitted (`n<3`, individual points shown). Every panel paragraph
ends with `Complete rows used: n=...; excluded for missing/invalid values: ...`.

## 7. Determinism

No random jitter unless `jitter: true` is set; then the seed is fixed and stored
in `chart_spec.json`. The same input and brief produce byte-identical CSV/JSON
and visually identical SVG (font substitution can change text metrics).

## 8. Anomalies and audit

- **Exclusion.** A row is excluded when x, y or group is missing, censored or
  non-numeric/non-finite; the reason (`column:missing_kind`) and `source_row` are
  written to `anomalies` (`kind: excluded_rows`), the count appears in the
  caption, and no value is imputed.
- **Outlier candidates.** Within each group, Tukey fences
  `[Q1 - 1.5·IQR, Q3 + 1.5·IQR]` are applied when `n ≥ 4` and `IQR > 0`; any
  value outside is written to `anomalies` (`kind: outlier_candidate`) with its
  `source_row`, fences and `action: retained and plotted; not removed`, and is
  summarised in `result.json:uncertainty`. Groups with zero IQR are not screened.
- **Duplicates.** Exact duplicate rows are counted in `anomalies`
  (`kind: duplicate_rows`) and kept as supplied; the user decides.
- **Audit (`audit.py`).** Recomputes every group mean/SD/error bound from
  `data_used.csv` and compares with `chart_spec.json`; matches each plotted row
  to its source `source_row` and column value; compares column-header unit,
  `chart_spec` unit, caption unit and SVG axis text; verifies the
  `output_contract` field checklist; reads PNG `pHYs`, SVG text/`<image>` and PDF
  font/header metadata; confirms panel letters, group names and `n=` labels are
  visible in the SVG; and keeps hard errors apart from warnings, anomalies and
  uncertainty.
