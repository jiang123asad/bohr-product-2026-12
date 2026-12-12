# Method: measuring a figure without inventing it

The Skill separates three kinds of statement. Every output item carries one of
them, and the validator rejects items without a locator.

| Level | Source | Examples |
|---|---|---|
| `visible` | pixel measurement | panel bbox, plot frame, colour series, legend colour region |
| `reported_in_caption` | caption or supplied table text | n, p, mean ± SD, test name, axis description |
| `inferred` | reviewed agent note or calibration trace | "the treated curve is lower", a digitised point |

## 1. Decoding and scale

- Pillow opens the image; `width`, `height`, `mode`, `dpi` and `format` are
  recorded.
- The analysis copy is at most 1200 px on the long side. `scale_to_original`
  is stored; every reported bbox is scaled back to original pixels.
- Background = median of the four corner RGB values.
- Ink = sum of absolute RGB differences from the background > 38 (structure)
  or > 60 (lines/colours).
- Content bbox = bounding box of ink on a sampling grid, padded by 2 px.
- `ink_fraction` = sampled ink pixels / sampled pixels; < 0.002 is treated as
  blank and cannot support `status: ok`.

## 2. Panels

1. For every x in the content bbox, count ink pixels down the page; track the
   first/last ink y.
2. A candidate spine is a column with >= 62% of content height inked **and** a
   horizontal ink run <= 7 px at mid-height. The thin-run test rejects filled
   bars whose edge is also a long vertical line.
3. Cluster candidate spines with a 3 px gap.
4. Adjacent spine pairs separated by 15–68% of content width define a panel.
   This handles left/right spines of each subplot and rejects the small gap
   between two spines of the same panel.
5. Inside a panel, long horizontal lines split rows when they are 12–75% of the
   panel height apart.
6. If no pair qualifies (e.g. only left+bottom axes), fall back to splitting on
   white gutters >= 3.5% of content width and >= 5% of content height.
7. At most six panels. Boxes are deduplicated by IoU > 0.75 and sorted
   top-to-bottom, left-to-right.

## 3. Plot frame

Within a panel, count ink per column/row:

- vertical lines: >= 35% of panel height;
- horizontal lines: >= 35% of panel width.

Frame = [leftmost vertical, topmost horizontal, rightmost vertical, bottommost
horizontal]. Confidence 0.85 when left and bottom exist, 0.45 with one
orientation, 0.2 otherwise. If no frame, the panel box is used and the
confidence says so.

## 4. Colour series

Pixels are quantised to 24-level RGB bins. A pixel is a series candidate when:

- HSV saturation >= 0.30 and value >= 0.25 (excludes white/grey/black and pale
  antialiasing);
- it is sufficiently different from the background;
- its bin has >= max(5, 0.06% of panel pixels).

Bins with hue within 0.075 (about 27°) are merged; the dominant bin supplies the
representative RGB/hex. Up to six series are kept. Each records pixel count,
fraction and bbox.

Grey/black is deliberately excluded: axes, text and error bars would otherwise
become fake "series". Coloured error bars may be included in a series bbox;
this is a known limit.

## 5. Legend

A legend colour region is reported when at least two series have coloured ink
in the upper-right 38% of a panel. The bbox is the region; `entries` stays `[]`
and `status` is `not_read`, because legend text is not OCR'd. A legend cannot
be inferred from colour alone.

## 6. Caption binding

Priority:

1. `case.json` `caption`, `figure_caption`, `figure_legend`, `legend_text`,
   `caption_text` (string or `{text, page, bbox, char_span}`);
2. `case.json.captions[]` first entry with text;
3. sidecar `<image>.caption.txt`, `<image>.legend.txt`, `<image>.txt`, or
   `<image>.json` with `caption`/`figure_caption`/`legend`;
4. first `Figure N`/`Fig. N` block in a supplied PDF's text, preferring the
   page named by `case.page`.

The caption is stored verbatim (whitespace normalized). It is never translated
or paraphrased.

## 7. Caption statistics

Patterns are applied in this order, and overlapping matches are all retained:

| Kind | Regex intent |
|---|---|
| sample_size | `n = <int>` |
| p_value | `p`/`P` `=`/`<`/`>` a decimal |
| mean_dispersion | `mean ± SD/SEM <number>` |
| dispersion | `SD`/`SEM` `=`/`:` number |
| confidence_interval | `95% CI` followed by up to 60 chars |
| significance | `*`/`**`/`***` or `P < 0.05` |
| test | t-test, ANOVA, Mann–Whitney, Wilcoxon, chi-square/χ², Kruskal–Wallis |
| axis_description | `x-axis`, `left axis`, ... up to 120 chars |
| scale_description | `log`, `logarithmic`, `linear`, `semi-log`, ... |
| unit_description | `units of ...`, `measured in ...` |

Each fact stores `text`, `start`, `end`, `source`, `page`, `bbox`. The validator
requires `caption_text[start:end] == text`, so a statistic cannot drift from
its quote.

## 8. Calibration and digitisation

Declared calibration:

```json
{"plot_bbox": [l,t,r,b], "xlim": [x0,x1], "ylim": [y0,y1],
 "xscale": "linear|log|ln", "yscale": "...", "series_colors": ["#rrggbb"]}
```

If `plot_bbox` is omitted, the first detected panel frame is used. If
`series_colors` is omitted, the panel's measured series colours are used.

For each x column in the plot box, take the median y of pixels within RGB
distance 55 of the target colour. Map:

- linear: `v = lim0 + f*(lim1-lim0)`;
- log10: `10**(log10(lim0) + f*(log10(lim1)-log10(lim0)))`;
- ln: `exp(ln(lim0) + f*(ln(lim1)-ln(lim0)))`.

Downsample to <= 400 points per series. Output `method`, `calibration_source`,
`pixel_to_data` and a caveat. No interpolation across gaps, no smoothing, no
fitting.

## 9. Agent notes

Accepted groups: `observations`, `axes`, `legend`, `panels`, `statistics`,
`unreadable`, `data_points`.

A note is accepted only if it has at least one locator: `page`, `bbox`,
`char_span`, `region`, or a `locator` object containing one of those.
`data_points` additionally require `calibration` or `source_file`. Rejected
notes are kept in `rejected_notes` with a reason; they are not merged.

Accepted notes are attached to the figure selected by `figure_id` or `page`,
otherwise the first figure. They are marked `reviewed_by_agent: true` and
appear in `observations`; their `evidence_type` is preserved.

## 10. Status

| Condition | Status |
|---|---|
| readable image + caption + measurable structure | `ok` |
| readable image, no caption | `partial` |
| caption, but blank/overexposed/no structure | `partial` |
| undecodable image | `partial` |
| no image and no rendered PDF page | `empty` |
| missing backend/path error | `error`/`partial` |

Unreadable tick/legend text does not force `partial`; it is a declared limit.

## 11. Boundary cases

- **Two panels with a ylabel in the gutter:** spine-pair detection uses the
  actual axes spines, not the white space, so the ylabel does not merge panels.
- **Bars:** a bar edge can be a long vertical line; the thin-run test rejects
  it, so bar charts do not become extra panels.
- **Overlaid curves:** same-colour overlap yields one trace; different colours
  yield separate traces but mutual occlusion leaves gaps.
- **Legend inside the plot:** colour region is reported only if it occupies the
  upper-right; a legend elsewhere may be missed and stays `not_read`.
- **Caption says "log axis" but ticks are linear:** the caption statement is
  reported as text; the axis scale stays `unknown` unless declared, because the
  image alone does not prove the scale.
