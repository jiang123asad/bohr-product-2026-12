# Method — deck generation and editing

## 1. Mode selection

- A `.pptx` referenced by `starting_deck`/`source_deck`/`input_pptx`/`deck_path`/
  `deck`, or the first non-template `.pptx` in the input directory → **edit**.
- Otherwise a PDF/text source → **generate**.
- A file named `template*.pptx` is never used as the starting deck.

## 2. Edit plan

The baseline plan comes from, in order:

1. `case.edit_plan` / `case.edits` / `case.operations` (dict or list);
2. simple instructions parsed from `task.md`:
   - `replace "A" with "B"`;
   - `shorten slide N [to M characters]`;
   - `set title of slide N to "..."`;
   - `notes to slide N: ...`;
   - `compress` / `reduce text`.
3. otherwise an empty plan (a no-op copy).

Agent edits `/app/work/edit_plan.json`; `--stage finalize` merges them.

## 3. Operation semantics

| Op | Effect | Preserves |
|---|---|---|
| `replace_text` | paragraph-level text replacement | first run's font/size/bold/italic/colour; paragraph bullet |
| `shorten_slide` | truncate each body paragraph at `max_chars` on a word boundary + `…` | run 0 formatting |
| `compress` | keep `max_bullets`, shorten to `max_chars` | paragraph formatting |
| `set_title` | title placeholder or first text shape | paragraph style |
| `set_notes` | notes text frame | slide content |
| `set_bullets` | replace body paragraphs | first paragraph's font |
| `delete_slide` | remove slide id + relationship | other slides |
| `reorder` | permutation of slide order | slide content |
| `add_slide` | new slide from a layout | template style |
| `normalize_grid` | move title/body to declared margins | text/formatting |

A replacement is applied per paragraph. If the find string spans runs, the
paragraph is rebuilt as one run with the first run's format. This is recorded in
`change_log.json` so a reviewer knows formatting inside that paragraph was
collapsed.

## 4. Grid audit

`grid_report.json`:

```json
{
  "slide_width_in": 13.333,
  "slide_height_in": 7.5,
  "slide_count": 4,
  "grid": {"title_left_values": [0.6], "title_top_values": [0.45],
           "title_left_consistent": true, "title_top_consistent": true},
  "fonts": ["Arial"], "font_sizes": [18.0, 28.0],
  "overflow_flags": [{"slide": 2, "shape": "Content", "risk": "high"}],
  "off_slide": [],
  "slides": [{"n": 1, "layout": "Title Slide", "title": "...", "shapes": [...]}]
}
```

Overflow is estimated from text length, box width/height and font size. It is a
warning, not a re-layout.

## 5. Numeric provenance

`numbers_in_text` extracts numeric tokens (including percentages and decimals).
A final-deck number is allowed if it occurs in:

- the starting deck text; or
- the source text (generate mode); or
- an explicit replacement string in an applied operation.

Everything else is written to `numeric_check.json` as
`numbers_not_in_source`, and the result becomes `partial` with an uncertainty
statement. The Skill does not silently delete the number.

## 6. Content preservation

`content_preservation` records:

- `before_chars`, `after_chars`, `delta_chars`;
- `unexplained_removed_chars` = max(0, before − after − characters named in
  operation `before` fields).

A large unexplained removal (>20 chars in the fixture) is disclosed. It does not
prove data loss, but it forces review.

## 7. Rendering

`render_preview` searches for LibreOffice. If absent,
`preview_not_rendered.json` records `rendered: false`, reason and checked paths.
The PPTX is reopened with python-pptx and its slide/text inventory is written to
`grid_report.json`, so the result can be inspected even without a renderer.

## 8. Determinism

Operations are applied in plan order. No random seed is used. The same starting
deck + plan produces the same text and slide order.
