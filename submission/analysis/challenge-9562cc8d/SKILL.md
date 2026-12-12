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
| `/input/case.json` | yes | data path, optional `chart`, `x`, `y`, `group`, `panel`, `uncertainty`, `unit`, `caption_requirements`, `output_contract` |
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
| `chart_spec.json` | semantic chart choice, mappings, scales, palette, panel layout, rejection reason |
| `data_used.csv` | exactly the rows/columns plotted, with derived summaries |
| `palette_check.json` | deuteranopia simulation, grayscale luminance and ΔE checks |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty |

## Workflow

### 1. Build the baseline figure

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

The baseline profiles the data, selects a chart, draws it, checks the palette and
writes the caption. If a requested chart is misleading, it is rejected in
`chart_spec.json` and a defensible alternative is drawn; the rejection is not
hidden.

### 2. Review the chart specification

Read `chart_spec.json`:

- `question` and `chart` — why this encoding;
- `x`, `y`, `group`, `panel` — actual columns and units;
- `uncertainty` — `95% CI`, `SEM`, `SD`, `IQR`, or `none`;
- `n` — per group and per panel;
- `palette` and `palette_check`;
- `rejected` — requested charts that were not used and why.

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
  "panel": null,
  "uncertainty": "95% CI",
  "unit": "g/plant",
  "title": "Yield by treatment",
  "palette": "okabe_ito"
}
```

Rerun with `--brief /app/work/figure_brief.json`. Only supported keys are
applied; unknown keys are reported.

### 4. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` checks that the SVG contains editable `<text>` and no embedded
raster, that the plotted rows match `data_used.csv`, that the caption carries n
and units, that the palette passes the declared checks, and that a rejected pie
request is disclosed.

## Method and rubric

1. **Question → encoding.**
   - distribution → box/violin/histogram;
   - comparison of means → dot/bar with CI;
   - trend over ordered time → line (individual points when n<3 per x);
   - association → scatter with a trend line only when a model is stated;
   - composition → stacked bar; pie only when the parts sum to a meaningful
     whole and there are ≤5 slices, otherwise rejected;
   - matrix → heatmap with a colour bar and a stated scale.
2. **Units in labels.** The axis label is `Outcome (unit)`, not `Outcome`. If the
   unit is unknown, the label says `unit unknown`; it is not omitted silently.
3. **Uncertainty.** The figure states what the error bars are: 95% CI, SEM, SD,
   IQR, or none. Error bars are computed from the plotted rows, not copied from
   a label. With n=1, no error bar is drawn and the caption says so.
4. **n is visible.** Group n appears in tick labels, the legend, or the panel
   subtitle. The caption repeats the total and per-group n.
5. **Colour-blind safety.** Default palette is Okabe-Ito. The Skill simulates
   deuteranopia, computes CIELAB ΔE between adjacent colours, and checks
   grayscale luminance separation. A palette that fails is flagged and a
   fallback palette/shape/linestyle is used.
6. **No chartjunk.** No 3D, no dual y-axes without an explicit justification, no
   truncated bar baseline for a mean comparison. A truncated axis is allowed for
   a line/scatter only when the caption says so.
7. **Editable output.** SVG text remains text (`svg.fonttype="none"`), no
   `<image>` embed. PNG is 300 dpi; PDF is vector.
8. **Caption.** One sentence on what is plotted, one on the encoding and
   uncertainty, one on n, one on the key pattern (without causal language).
9. **Traceability.** `data_used.csv` contains exactly the rows used, including
   derived mean/CI rows; `chart_spec.json` records the transformation.

### Quality bar

- A reader can reconstruct the figure from `chart_spec.json` + `data_used.csv`.
- The caption, axis labels and legend agree on units and n.
- The palette check is reproducible and its pass/fail is explicit.
- The SVG opens in a vector editor with editable text.

## Failure handling

| Situation | Action |
|---|---|
| No table | `status: empty`; list paths |
| No numeric y | `status: partial`; write a table inventory, no fake chart |
| Requested pie for comparison | reject with reason; draw a dot/bar alternative |
| Unit missing | label `unit unknown`; caption says so |
| n=1 in a group | no error bar; caption says n=1 |
| All values identical | draw a strip/dot plot; caption says zero variance |
| Too many categories (>12) | aggregate or use a heatmap; disclose |
| Non-finite values | drop with a count; list in `data_used.csv` exclusions |
| Matplotlib missing | write `chart_spec.json` + caption + a text result; state missing capability |
| Font missing | fall back to DejaVu Sans; record in `chart_spec.json` |
| Palette fails | use fallback + shapes; keep the failed check in `palette_check.json` |
| SVG contains raster | fail validation and rewrite |

## Limits

- The Skill does not perform inference; error bars are descriptive unless a
  model/CI procedure is stated.
- Colour-blind simulation covers deuteranopia, not every visual condition.
- The chart choice is a defensible default, not a guarantee of journal
  compliance.
- It does not produce interactive or animated figures.

## Minimal synthetic example

`examples/mini_case.json` + `examples/mini_viz.csv` produce a two-panel figure
(bar with 95% CI and a line with individual points). The self-test reports:

- 2 panels, 28 plotted rows;
- SVG contains `<text>` and no `<image>`;
- caption includes n, CI and unit;
- palette check passes;
- a requested pie chart is rejected with a reason.

`examples/mini_pie_case.json` exercises the rejection path. See
`examples/expected.md`. These are synthetic engineering results.
