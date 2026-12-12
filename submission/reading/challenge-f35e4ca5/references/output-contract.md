# Output contract

`result.json` is UTF-8 JSON, deterministic for the same input.

## Required top-level fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | from the case; `unknown-case` if absent |
| `challenge_id` | string | `challenge-f35e4ca5` |
| `status` | `ok \| partial \| empty \| error` | overall outcome |
| `output_contract` | any | verbatim case contract or `null` |
| `summary` | string | what was measured and what is missing |
| `artifacts` | list | `{path, kind, sha256, bytes, note}` |
| `evidence` | list | `{claim, source, locator, quote?, kind}` |
| `uncertainty` | list | disclosed measurement limits |
| `missing` | list | absent caption, calibration, labels, tables |
| `sources` | list | `{path, sha256, status, bytes, note}` |
| `change_records` | list | `{at, action, version}` |
| `validation` | object | `validate.py` report; `ok: null` until run |
| `contract_compliance` | object | `preserved`, `mapped`, `unmapped`, `null_keys` |

## Figure fields

| Field | Invariant |
|---|---|
| `figure_id` | `figure-01`, `figure-02`, ... unique |
| `source_file` | absolute path of the image or rendered page |
| `page` | 1-based source page or `null` |
| `width`, `height` | original pixel dimensions; positive |
| `dpi` | embedded DPI list or `null` |
| `readable` | boolean; false with `error` |
| `ink_fraction` | sampled ink / sampled pixels |
| `content_bbox_pixels` | `[x0,y0,x1,y1]` in original pixels |
| `panel_count` | equals `len(panels)` |
| `panels[]` | see below |
| `series[]` | flattened panel series with `panel_index` |
| `legend` | `{detected, panels, entries, status, reason}` |
| `caption` | `{text, source, page, bbox, char_span}` or `null` |
| `caption_facts[]` | statistics/axis facts with spans |
| `caption_sentences[]` | sentence list with offsets |
| `unreadable[]` | regions that cannot be transcribed |
| `data_extraction` | `{status, reason, attempted, calibration?, series?}` |
| `calibration` | declared calibration or `null` |
| `agent_notes[]` | accepted notes only |

## Panel fields

| Field | Invariant |
|---|---|
| `index` | 1-based within figure |
| `bbox_pixels` | inside the image |
| `plot_frame_pixels` | inside/near the panel, or `null` |
| `frame_confidence` | 0–1 |
| `axis_lines` | left/right/top/bottom bboxes or `null` |
| `scale_x`, `scale_y` | `linear`, `log`, ... or `unknown` (never inferred from pixels alone) |
| `tick_labels` | `{status: "not_read", reason}` |
| `axis_titles`, `units` | `null` + `status: "not_read"` unless supplied |
| `series[]` | `{rgb, hex, pixel_count, pixel_fraction, bbox_pixels, visible}` |
| `legend` | `{detected, bbox, entries, status, reason}` |
| `panel_label` | `{value, bbox_pixels, status}` |

## Caption fact fields

| Field | Invariant |
|---|---|
| `kind` | one of the documented statistic/axis kinds |
| `text` | verbatim substring of `caption_text` |
| `start`, `end` | `0 <= start < end <= len(caption_text)` |
| `source` | caption source path/locator |
| `page`, `bbox` | inherited from caption, may be `null` |
| `evidence_type` | `reported_in_caption` |

## Observations

Each observation:

```json
{
  "figure_id": "figure-01",
  "panel": 1,
  "kind": "panel_structure | series_colour | caption | <stat kind>",
  "statement": "...",
  "evidence_type": "visible | reported_in_caption | inferred",
  "locator": {"image": "...", "bbox": [..], "page": null, "source": "...", "char_span": [..]},
  "basis": "...",
  "reviewed_by_agent": false
}
```

- At least one locator key must be non-empty.
- `visible` statements describe pixels only.
- `reported_in_caption` statements quote caption text.
- `inferred` statements must be agent notes or calibrated traces; they are never
  presented as direct observation.
- A `data_point` observation requires a data file or calibration.

## `data_extraction`

| Status | Meaning |
|---|---|
| `not_extracted` | no calibration/data; `points` must be empty |
| `ok` | calibration declared and at least one point traced |
| `no_pixels_matched` | calibration declared, colour tolerance matched nothing |
| `invalid` | calibration outside image or malformed |
| `not_attempted` | Pillow/image unavailable |

When `ok`, each series has `n_points == len(points)`, `method` and
`calibration_source`.

## Tables

`tables[]`: `{id, source, page, header, rows, n_rows, n_cols, units_in_header,
notes, verbatim}`.

- Rows are rectangular; empty cells are `""`.
- `units_in_header` maps header text to the unit found in parentheses or
  brackets.
- Table cells are never converted or rounded.

## Counts

`counts` must equal the arrays:

`figures`, `readable_figures`, `panels`, `series`, `caption_facts`, `tables`,
`observations`, `accepted_notes`, `rejected_notes`.

## Contract aliases

`caption`/`caption_text`, `panels`/`axes`/`legend`/`units`/`data_points` ->
`figures`, `statistics` -> `statistics`, `observations` -> `observations`,
`tables` -> `tables`, `unreadable` -> `unreadable`, `figure`/`figures` ->
`figures`.

Unknown keys become `null` and are listed in `contract_compliance.unmapped`.

## Validator invariants

1. Required keys, vocabulary, case id, contract echo, artifact/source hashes.
2. Figure dimensions positive; panel bboxes inside the image; frame inside or
   near the panel.
3. `panel_count == len(panels)`; every panel has an index and bbox.
4. Caption facts: span inside caption text and `text == caption[start:end]`.
5. `data_extraction.not_extracted` implies no points; `ok` requires calibration
   and `n_points == len(points)`.
6. Every observation has a valid evidence type and a locator.
7. Every unreadable region has bbox, status and reason.
8. Tables are rectangular with consistent counts.
9. Counts match the arrays; `ok` implies a readable figure and a caption.
