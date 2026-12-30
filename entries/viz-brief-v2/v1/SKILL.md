---
name: semantic-figure-builder
description: Build a publication-ready figure from a supplied table by choosing the chart from the data's semantics rather than from a style menu. It puts units in axis labels, shows a defensible uncertainty interval, prints n, uses a colour-blind-safe palette checked by simulation, rejects misleading chart types, and writes an editable SVG plus a 300-dpi PNG/PDF, a data-used table, a chart specification and a caption. Use when a task provides measurements and asks for a bar/line/scatter/box/heatmap figure, a multi-panel figure, colour accessibility, editable vector output, or a figure caption.
---

# Semantic figure builder

A chart is an argument about the data. This Skill chooses the encoding from the
question (distribution, comparison, trend, association, composition), documents
the choice in `chart_spec.json`, and refuses encodings that would misrepresent
the data (for example, a pie chart for a mean comparison). The output is a real
editable SVG plus a high-resolution raster and a caption that states n,
uncertainty and the statistical encoding.

## When to use

Use when the input contains:

- a tidy table or a table that can be reshaped to one outcome and at least one
  group/time variable;
- a figure request (chart type optional), caption requirements, or a journal
  style;
- a need for colour-blind-safe, editable, reproducible output.

Typical triggers: `make a figure`, `plot`, `chart`, `bar chart`, `line plot`,
`box plot`, `heatmap`, `multi-panel`, `colour blind`, `editable SVG`,
`figure caption`, `作图`, `可视化`, `配色`, `误差线`, `图注`.

Do not use for: interactive dashboards, maps, network diagrams, or statistical
testing. Those are separate tasks.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | data path, optional `chart_plan`/`figure_plan` panels or flat `chart`, `x`, `y`, `group`, `facet`, `error`, `unit`, `title`, and `output_contract` |
| `/input/task.md` | no | figure brief, journal style, panel layout |
| supplied data | yes | CSV/XLSX/SQLite/JSON table |

The script reads actual tables and resolves columns by name and role. It does
not invent a unit or an n.

## Outputs

| File | Purpose |
|---|---|
| `figure.svg` | editable vector; text stays as `<text>`, not paths |
| `figure.png` | 300-dpi raster preview |
| `figure.pdf` | vector PDF for print |
| `caption.md` | caption with chart type, n, uncertainty, units and statistics |
| `chart_spec.json` | figure size, panels with mapping/n/missing/groups, chart switch reason, palette check, statistical encoding |
| `data_used.csv` | exactly the observations plotted, each with its `source_row` |
| `palette_check.json` | deuteranopia simulation, grayscale luminance and ΔE checks |
| `result.json` | case id, status, contract fields, counts, figures, evidence, duplicate rows, uncertainty |

## Workflow

### 1. Build the baseline figure

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

The baseline profiles the data, selects a chart, draws it, checks the palette and
writes the caption. If a requested chart is misleading, it is converted to a
defensible alternative and the reason is recorded in the `chart_spec.json`
panel's `chart_switch_reason` (and in `result.json:figures[]`); the switch is
not hidden.

### 2. Review the chart specification

Read `chart_spec.json`:

- `figure` — width/height in mm, PNG dpi, editable-text flag, font family;
- `panels[]` — `panel`, `chart`, `mapping` (`x`, `y`, `group`), `n`, `missing`,
  `groups` (with n/mean/SD/error bounds and `error_label`), `bins`,
  `chart_switch_reason`, `spec` (unit, error, labels);
- `statistical_encoding` — `error_bars`, `n`, `missing_excluded`, `tests`;
- `palette_check` — the palette check copied to `palette_check.json`.

A requested chart that was rejected is recorded in `chart_switch_reason`;
`result.json:figures[]` also carries `requested_chart`.

If the brief names a chart, check that the data support it. A bar chart of a
continuous distribution hides the shape; a line chart implies an ordered x; a
pie chart implies parts of a whole and is rejected for group comparisons.

### 3. Adjust the brief and rerun

Save `/app/work/figure_brief.json`:

```json
{
  "chart": "box",
  "x": "treatment",
  "y": "yield",
  "group": "site",
  "error": "ci",
  "unit": "g/plant",
  "title": "Yield by treatment",
  "width_mm": 85,
  "height_mm": 70
}
```

Rerun with `--brief /app/work/figure_brief.json`. Keys understood by the
planner are applied; other keys have no effect.

### 4. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` checks that the SVG contains editable `<text>` and no embedded
raster, that the plotted rows match `data_used.csv` and exist in the source
column, that the caption carries n, the error definition and the source line,
that the palette passes the declared check, and that the output contract was
copied verbatim.

## Method and rubric

1. **Question → encoding.**
   - distribution → box/violin/histogram;
   - comparison of means → dot/bar with CI;
   - trend over ordered time → line (individual points when n<3 per x);
   - association → scatter with a trend line only when n≥5;
   - composition → stacked bar; a requested pie chart is rejected with a
     recorded reason (angle/area encodings and a colour-only legend fail in
     grayscale) and replaced by a bar or stacked bar;
   - matrix → heatmap with a colour bar and a stated scale.
2. **Units in labels.** The axis label is `Outcome (unit)` when a unit is
   available from the brief or the column header; no unit is invented.
3. **Uncertainty.** The chart spec and caption state what the error bars are:
   95% CI, SEM, SD, IQR, or none. Error bars are computed from the plotted rows,
   not copied from a label. With n=1, no error bar is drawn and the caption says
   so.
4. **n is visible.** Categorical ticks and line legends carry `n=...` (a
   single-series line prints `n = ...` in the corner); the caption repeats the
   total and per-group n.
5. **Colour-blind safety.** Default palette is Okabe-Ito. The Skill simulates
   deuteranopia, computes CIELAB ΔE between colour pairs, and checks grayscale
   luminance separation against the thresholds recorded in
   `palette_check.json`; a failed check is reported in `uncertainty`.
6. **No chartjunk.** No 3D; thin spines; a bar chart with a positive baseline
   is switched to dots when the relative range is <15% so small differences are
   not exaggerated.
7. **Editable output.** SVG text remains text (`svg.fonttype="none"`), no
   `<image>` embed; heatmap cells and colour bars are vector patches
   (`pcolormesh`, colour-bar rasterisation disabled). PNG is 300 dpi; PDF is
   vector. Multi-panel figures carry `(A)`, `(B)`, ... at the start of each
   panel title.
8. **Caption.** One sentence on what is plotted and the unit, one on the
   encoding and error definition (or `no error bars`), per-group n, the complete
   row count as `n=...` and the excluded count, plus a `Source:` line.
9. **Traceability.** `data_used.csv` contains exactly the observations plotted,
   each with its `source_row`; `chart_spec.json` records the mappings, group
   summaries, transforms and any chart rejection. For a comparison chart with no
   group column, the categorical x column is reused as the group and recorded in
   `mapping.group`.

### Quality bar

- A reader can reconstruct the figure from `chart_spec.json` + `data_used.csv`.
- The caption, axis labels and legend agree on units and n.
- The palette check is reproducible and its pass/fail is explicit.
- The SVG opens in a vector editor with editable text.

## Failure handling

| Situation | Action |
|---|---|
| No table | `status: empty`; list searched paths |
| No numeric y | `status: partial`; the attempted plan and error are recorded, no fake chart |
| Requested pie for comparison | reject with reason in `chart_switch_reason`; draw a bar or stacked bar |
| Unit missing | axis and caption use the column label; no unit is invented |
| n=1 in a group | point only; interval width is zero and per-group `n=1` is shown |
| All values identical | plotted as supplied; zero-width intervals, no fabricated variation |
| Many categories (>8) | sequential palette with legend labels; disclosed in spec |
| Non-finite values (`inf`/`nan`) | excluded like missing values; counted in `missing` |
| Matplotlib missing | write `chart_spec.json` + caption + `result.json` (`partial`); state missing capability |
| Font missing | fall back to DejaVu Sans; record `font_family` in `chart_spec.json` |
| Palette fails | keep the explicit palette and failed check in `palette_check.json`; report in `uncertainty` |
| SVG contains raster | flagged by `validate.py` warning; use vector patches (heatmaps use `pcolormesh`) |

## Limits

- The Skill does not perform inference; error bars are descriptive unless a
  model/CI procedure is stated.
- Colour-blind simulation covers deuteranopia, not every visual condition.
- `svg.fonttype="none"` keeps text editable but does not embed fonts; appearance
  depends on fonts installed on the viewer's machine.
- The chart choice is a defensible default, not a guarantee of journal
  compliance.
- It does not produce interactive or animated figures.

## Minimal synthetic example

`examples/mini_case.json` + `examples/mini_viz.csv` produce a two-panel figure
(bar with 95% CI and a line with individual points). The self-test checks and
reports:

- 2 panels and 56 plotted rows (28 complete rows × 2 panels), 2 exclusions per panel;
- SVG contains `<text>` and no `<image>`; panel titles start `(A)` / `(B)`;
- caption includes `n=`, 95% CI and unit;
- palette check passes; PNG is 300 dpi;
- a requested pie chart is rejected with a reason.

`examples/mini_pie_case.json` exercises the rejection path. See
`examples/expected.md`. These are synthetic engineering results.
