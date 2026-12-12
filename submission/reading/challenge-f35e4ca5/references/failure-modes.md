# Failure modes

## No image

| Situation | Result |
|---|---|
| No image and no PDF | `status: "empty"`; no figure record; `missing` names the image |
| PDF present but no renderer | `partial`/`empty`; uncertainty says install PyMuPDF or `pdftoppm` |
| Case image path wrong | basename search; if still absent, treated as no image and disclosed |

## Unreadable image

| Situation | Detection | Action |
|---|---|---|
| Corrupt/truncated file | Pillow raises | `readable: false`, `error`, `partial` |
| Pillow missing | import guard | `error: "Pillow not installed"`, `partial`, no pixel claims |
| All-white / overexposed | `ink_fraction < 0.002` | not `ok`; caption may exist but no structure |
| Extreme aspect ratio | width/height recorded | panels may be one; bbox disclosure only |

## Missing caption

- `caption: null`, `caption_text: null`.
- No axis labels, units or statistics are inferred from the image.
- `status: "partial"`, `missing` includes the caption and its consequence.
- If an agent supplies a caption through notes, it is treated as an agent note
  with a locator, not as the paper's caption.

## Unreadable labels (normal condition)

Without OCR, the Skill cannot read tick numbers, axis titles, units or legend
entries. It emits:

- `tick_labels.status: "not_read"`;
- `axis_titles`/`units` `null` with `status: "not_read"`;
- `legend.entries: []`, `legend.status: "not_read"`;
- `unreadable[]` regions with bboxes;
- `labels.ocr_available: false`.

This does **not** force `partial`; it is a declared design limit. The agent may
transcribe them into `figure_notes.json` with a bbox. A transcription without a
bbox is rejected.

## No calibration or data

`data_extraction`:

```json
{"status": "not_extracted",
 "reason": "no calibration and no supplied data file; pixel values are not converted to data",
 "attempted": false}
```

- `data_points` stays `[]` in the figure contract alias.
- The report shows the reason; no axis values are guessed from tick spacing.
- A caption statement such as "p = 0.02" is `reported_in_caption`, not a data
  point.

## Invalid calibration

| Problem | Status |
|---|---|
| `plot_bbox` outside image | `invalid`, no points |
| `xlim`/`ylim` missing or equal | `not_attempted`/`invalid` |
| `series_colors` malformed | that colour skipped; other colours still tried |
| no pixel within tolerance | `no_pixels_matched`; `points: []` |

## Agent notes

| Problem | Action |
|---|---|
| No locator | rejected; reason recorded; not merged |
| Data values without calibration/source | rejected |
| Non-object item | rejected |
| Unknown group | not read; stays in the file only |
| Conflicting labels for the same panel | both accepted; the conflict is visible in `observations`; no silent resolution |

## Tables

| Situation | Action |
|---|---|
| CSV malformed | table skipped; other tables kept; `missing` note |
| Ragged rows | padded with `""` to max width |
| Inline table with `rows` | accepted verbatim |
| PDF table detector unavailable | no PDF table; supplied CSV/JSON still parsed |
| Units not in header | `units_in_header: {}`; no unit invented |

## Contract and validation

| Situation | Action |
|---|---|
| Unknown contract key | `null` + `contract_compliance.unmapped` |
| Contract expects `data_points` | mapped to `figures` (where `data_extraction` lives); if a flat list is required, it is `[]` unless calibration produced points |
| Validator error | fix the bbox/span/locator; do not delete the observation |
| Validator warning about tick labels | expected; not a failure |

## Status matrix

| Image | Caption | Structure | Calibration | Status |
|---|---|---|---|---|
| readable | yes | yes | optional | `ok` |
| readable | no | yes | optional | `partial` |
| readable | yes | no | optional | `partial` |
| unreadable | any | — | — | `partial` |
| none | — | — | — | `empty` |
