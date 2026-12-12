---
name: scientific-figure-interpreter
description: >-
  Interpret a scientific figure image or PDF page: measure panels, plot frames
  and colour series, bind the caption and its statistics, describe axes, units,
  legends and panel structure, and separate what is visible from what is
  reported or inferred. Use when a task supplies a figure image (PNG/JPEG/TIFF),
  a figure page from a PDF, and the original tables, and asks for axis/unit
  reading, panel/legend mapping, statistical annotation extraction, or a
  structured figure description without invented data points. Triggers:
  科研图表解析, 读图, 坐标轴与单位, 图例, 多子图, 曲线数据提取, 误差线,
  figure caption binding, chart digitisation with calibration.
---

# Scientific figure interpreter

Reads a real figure as an image, measures its geometry, binds the caption, and
produces a structured, locator-bearing description. It distinguishes three
epistemic levels:

- **visible** — measured from pixels (panel boxes, plot frame, coloured series,
  legend colour region);
- **reported** — stated in the caption or a supplied table (n, p, mean ± SD,
  axis descriptions);
- **inferred** — only from reviewed agent notes or a declared calibration trace,
  never silently mixed with the first two.

It does not invent data points. Values appear only when a data file is supplied
or the case declares a pixel-to-data calibration.

## When to use

Use when the input contains:

- one figure image (or a PDF page that can be rendered), and
- a task asking for axis type/ticks/units, legend/series mapping, panel
  structure, statistical annotations, curve/point extraction, or a caption-
  grounded description.

Typical requests: "what do the axes and units say", "which panel is which",
"extract the legend", "read n and p from the caption", "digitise this curve",
"tell me what is visible vs inferred", "flag unreadable labels".

Do not use for: inventing missing panels, reading text from a scan without OCR
or agent transcription, interpreting the biology/mechanism, or reproducing the
experiment. Those are separate tasks.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | usually | case id, `image`/`images`/`figure` path, optional `pdf`, `page`, `caption`, `tables`, `calibration`, `output_contract` |
| `/input/task.md` | optional | task instructions |
| `/input/*.png|jpg|jpeg|tif|tiff|webp` | yes, unless a PDF page is rendered | the original figure image(s) |
| `/input/*.pdf` | optional | used for caption text and page rendering when no image is supplied |
| `/input/*.csv|tsv|json` | optional | the original tables ("all original tables") |
| `/app/work/figure_notes.json` | optional | agent transcription of axis titles, tick values, legend entries and visual observations |

The case may provide `caption`, `figure_caption`, `legend_text` or a `captions`
list; if none exists the parser looks for a sidecar `.caption.txt`,
`.legend.txt` or `.json`, then for a `Figure N` block in the PDF text. Missing
caption stays `null` and lowers status to `partial`.

The table list may contain paths or inline objects with `rows`/`header`. CSV,
TSV, list-of-dict JSON and `{rows, header}` JSON are supported, plus tables
found by PyMuPDF in supplied PDFs.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | figures, panels, series, caption, caption facts, statistics, observations, unreadable regions, tables, rejected notes, counts, evidence, uncertainty, missing, sources, contract |
| `figures.json` | figure/panel/table model |
| `observations.json` | visible/reported/inferred observations plus rejected notes |
| `panels.csv` | one row per panel: bbox, frame confidence, series count, legend flag |
| `tables.csv` | supplied tables flattened (verbatim cells) |
| `figure-report.md` | human-readable report with caption quotes, panel table, unreadable regions and data-extraction status |

Top-level aliases for contracts: `caption`/`caption_text`, `panels`, `axes`,
`legend`, `statistics`, `data_points`, `observations`, `tables`, `units`,
`unreadable`, `figures`.

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Measure and produce the baseline

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work
```

This writes a complete `result.json`, even if the image cannot be decoded or no
caption exists.

### 2. Read the measured structure and flag gaps

Read `figure-report.md` and `result.json:unreadable`. The script does **not**
OCR tick labels, axis titles or legend text. If the task requires them, inspect
the image (or `panels.csv` bboxes) and write `/app/work/figure_notes.json`.

### 3. Supply agent transcription (only where needed)

```json
{
  "axes": [
    {"axis": "x", "label": "Time", "unit": "s", "scale": "linear",
     "evidence_type": "visible", "bbox": [120, 520, 740, 560]}
  ],
  "legend": [
    {"entry": "control", "color": "#1f77b4", "evidence_type": "visible",
     "bbox": [560, 60, 730, 130]}
  ],
  "observations": [
    {"statement": "the treated curve lies below the control curve",
     "evidence_type": "visible", "bbox": [120, 60, 740, 500]}
  ],
  "unreadable": [
    {"region": "y tick labels", "bbox": [80, 60, 115, 500], "reason": "blurred"}
  ]
}
```

Every note must carry a page, bbox, region or char span. A note without a
locator is rejected and listed in `rejected_notes`. A note that supplies data
values is rejected unless the case declares `calibration` or a source data file.

### 4. Optional calibrated digitisation

Declare the pixel box and data limits:

```json
{
  "calibration": {
    "plot_bbox": [116, 30, 741, 515],
    "xlim": [0, 10], "ylim": [-1.2, 1.2],
    "xscale": "linear", "yscale": "linear",
    "series_colors": ["#1f77b4", "#d62728"]
  }
}
```

`run.py` traces the median y of each colour per pixel column, maps it through
the declared limits, and writes points with `method` and `caveat`. It does not
smooth, fit or extrapolate. Without this block, `data_extraction.status` is
`not_extracted` and `points: []`.

### 5. Validate

```bash
python "$SKILL_DIR/scripts/validate.py" \
  --input /input \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit 0 = no structural errors. Warnings about unread tick labels are expected
and are not failures.

### 6. Self-test

```bash
python "$SKILL_DIR/scripts/selftest.py"
```

Generates a two-panel PNG and a CSV table at runtime; expects
`SELF-TEST PASS`.

## Method and rubric

### Image and panel measurement

1. Decode with Pillow; record width, height, mode, DPI and embedded format. A
   downscaled copy (max 1200 px) is used for speed; all boxes are scaled back to
   original pixels.
2. Background is the median corner colour. Content bbox is the bounding box of
   pixels whose RGB distance from the background exceeds 38.
3. Panel detection: find columns with a long, thin dark line covering at least
   62% of content height (axis spines). Adjacent spine pairs 15–68% of content
   width apart define a panel. A panel is split horizontally when two long thin
   horizontal lines 12–75% of its height apart exist. If no spine pair exists,
   fall back to white-gutter splitting.
4. Plot frame: leftmost/rightmost long vertical line and top/bottom long
   horizontal line inside a panel. Confidence 0.85 when left and bottom exist,
   0.45 when only one orientation exists, 0.2 otherwise.
5. Series: quantize saturated colours (HSV saturation >= 0.30, value >= 0.25),
   filter pale blends, group by hue within 0.075, keep up to six groups. Each
   group records RGB, hex, pixel count, fraction and bbox. Gray/black is not a
   series.
6. Legend: a colour region in the upper-right 38% of a panel with at least two
   series. Its **text is not read**; `entries: []`, `status: "not_read"`.

### Caption and statistics

Caption is a verbatim block, not a paraphrase. Statistics are regex-bound to
character spans in that block:

| Kind | Pattern examples |
|---|---|
| `sample_size` | `n = 12` |
| `p_value` | `p = 0.02`, `P < 0.001` |
| `mean_dispersion` | `mean ± SD 4.2` |
| `dispersion` | `SD = 0.11`, `SEM 0.05` |
| `confidence_interval` | `95% CI ...` |
| `significance` | `*`, `**`, `***`, `P < 0.05` |
| `test` | `t-test`, `ANOVA`, `Mann–Whitney`, `Wilcoxon`, `χ²` |
| `axis_description` | `x-axis ...`, `left axis ...` |
| `scale_description` | `log`, `logarithmic`, `linear` |
| `unit_description` | `units of mV`, `measured in s` |

Every fact carries `source`, `page`, `bbox` and `char_span`. The validator
re-checks that `caption_text[start:end] == fact.text`.

### Visible vs reported vs inferred

- `visible`: pixel geometry, colour series, image dimensions, panel boxes.
- `reported_in_caption`: caption sentences and statistics, supplied table cells.
- `inferred`: agent notes tagged `inferred`, and calibrated traces (which are
  measurements of pixels, not the authors' data).

The result exposes three buckets plus a combined `observations` list. An
observation without a locator fails validation. A `data_point` observation is
only accepted when it comes from a data file or calibration.

### Status thresholds

| Condition | Status |
|---|---|
| readable image + caption + at least one panel with frame/series/ink | `ok` |
| readable image but no caption | `partial` (caption missing) |
| caption but no measurable structure (blank/overexposed) | `partial` |
| image cannot be decoded | `partial`, `missing` names the image |
| no image and no renderable PDF page | `empty` |
| unreadable case/backend | `error`/`partial` with reason |

Unreadable tick/legend text is disclosed but does not by itself force
`partial`; it is a known limit of the no-OCR design.

### Contract handling

`output_contract` is preserved verbatim. Recognized keys map to the aliases
above; unknown keys become `null` and are listed in
`contract_compliance.unmapped`.

## Failure handling

| Situation | Action |
|---|---|
| No image/PDF | `empty`; no figure record |
| PDF only, no renderer | `empty`/`partial`; install PyMuPDF or `pdftoppm` |
| Corrupt image | `readable: false`, error recorded, `partial` |
| No caption | caption `null`; axis/units/statistics not invented; `partial` |
| Caption in a scanned image, no OCR | `unreadable` region; `missing` says OCR/agent transcription needed |
| Legend text unreadable | `legend.entries: []`, `status: not_read`; colour series still reported |
| No calibration/data | `data_extraction.status: not_extracted`, `points: []` |
| Agent note without locator | rejected with reason, not merged |
| Agent data values without calibration | rejected with reason |
| Calibration outside image | `data_extraction.status: invalid`, no points |
| Table parse failure | table omitted with a missing note; other tables kept |
| Contract unknown keys | `null` + `unmapped` |

## Limits

- No OCR engine: axis titles, tick values, units and legend entries are not
  transcribed by the script. They must come from the caption, a supplied table,
  structured case fields, or agent notes.
- Panel detection assumes rectilinear axes/spines; microscopy, gel, spectra
  with irregular frames and heavily overlaid annotations may be one panel or
  mis-split, and the confidence/bboxes show what was measured.
- Colour series are pixel clusters, not identified molecules/conditions.
- Calibrated traces are pixel medians; overlapping series, dashed lines and
  anti-aliasing can produce gaps or mixing.
- No error bars are extracted from pixels; caption-reported error semantics are
  retained only as text.
- Pixel measurements are downscaled and scaled back, so bboxes carry ±1–2 px.
- No claim of benchmark accuracy.

## Minimal example (synthetic, not a formal case result)

`examples/mini_case.json` is labelled **SYNTHETIC EXAMPLE — NOT A FORMAL CASE
ANSWER**. It references `mini_figure.png` (generated by
`examples/build_fixture.py`, not shipped as a binary) and a caption with
`n = 8`, `p = 0.04` and `mean ± SD`, plus an inline table. Expected: one figure,
two panels, at least two colour series, caption facts bound, `data_points`
empty without calibration, `unreadable` tick/legend regions, status `ok`.
Run:

```bash
python "$SKILL_DIR/examples/build_fixture.py" /tmp/mini_fig
python "$SKILL_DIR/scripts/run.py" --input /tmp/mini_fig --out /tmp/mini_fig_out --work /tmp/mini_fig_work
```

See `examples/expected.md`. All values are synthetic.

## Files

```
SKILL.md
scripts/run.py                 image measurement, caption binding, tables, output
scripts/validate.py            independent bbox/span/locator/contract checks
scripts/selftest.py            synthetic two-panel end-to-end test
scripts/reading_common.py      shared IO/PDF/validation helpers
references/method.md           measurement, calibration and epistemic rules
references/output-contract.md  field-by-field schema and invariants
references/failure-modes.md    missing caption/OCR/calibration handling
examples/mini_case.json        synthetic input
examples/build_fixture.py      generates the synthetic PNG + table at runtime
examples/expected.md           expected synthetic output, clearly marked
```

Version 1.0.0. Python 3.10+. Optional: Pillow (image analysis), PyMuPDF or
Poppler (PDF page rendering/table extraction), matplotlib only for the
self-test fixture. Standard library alone cannot measure images; the Skill
reports `Pillow not installed` honestly.
