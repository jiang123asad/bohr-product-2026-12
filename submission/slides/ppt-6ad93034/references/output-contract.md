# Output contract — deck generation and editing

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`. Recognized contract keys
are aliased at the top level.

## `deck.pptx`

- opens with python-pptx;
- slide count = `counts.slides`;
- every slide has editable text shapes;
- notes are preserved/added;
- in edit mode, the starting deck is also at `versions/v1_starting.pptx`.

## `change_log.json`

```json
{
  "mode": "edit",
  "operations": [
    {"op_id": "E001", "op": "replace_text", "slide": null, "status": "applied",
     "hits": 1, "before": ["..."], "after": ["..."], "detail": "1 paragraph(s) changed"},
    {"op_id": "E002", "op": "shorten_slide", "slide": 2, "status": "applied",
     "changed": 2, "before": ["..."], "after": ["..."]}
  ],
  "content": {"before_chars": 300, "after_chars": 260, "delta_chars": -40,
              "unexplained_removed_chars": 0}
}
```

Status: `applied`, `skipped`, `error`. A no-op is explicit.

## `diff.md`

Markdown table: op id, kind, slide, status, before, after. Truncated to 90 chars
per cell for readability; full text is in `change_log.json`.

## `edit_plan.json`

Baseline plan with `operations`, `supported_ops`, `source_slide_count`, and a
note pointing to `/app/work/edit_plan.json`. In generate mode it contains the
generation log.

## `grid_report.json`

Slide size, per-slide shapes (name, type, geometry, text, font sizes/families,
overflow risk), title consistency, off-slide list, editable/non-text counts.

## `numeric_check.json`

```json
{
  "violations": [
    {"slide": 2, "shape": "Content Placeholder 2",
     "numbers_not_in_source": ["12"], "text": "..."}
  ],
  "policy": "every number in the final deck must occur in the source deck/text or an explicit replacement"
}
```

## `outline.json`

Generate mode only: the same outline schema as the paper-to-deck Skill
(role, message, anchor, bullets, notes, verification).

## Preview

Exactly one of a real `preview.pdf`/`preview.png` or
`preview_not_rendered.json` with `rendered: false`, `reason`, `checked_paths`.

## Status semantics

- `ok`: deck written, operations applied or a generated deck exists, no errors
  and no numeric violations.
- `partial`: operation errors, numeric violations, overflow/off-slide flags,
  unexplained content removal, or a missing capability.
- `empty`: no deck and no source.
- `error`: starting deck/case unreadable.

## Counts

`source_slides`, `slides`, `operations`, `applied`, `errors`, `overflow_flags`,
`off_slide`, `numeric_violations`, `preview_rendered`.
