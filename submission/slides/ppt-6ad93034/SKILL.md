---
name: academic-deck-generator-editor
description: Generate an academic PPTX from a paper, or edit an existing deck with an explicit, reversible operation log. It inventories the starting deck, applies text replacements, shortening, titles, notes, bullet sets, slide add/delete/reorder and grid normalisation while preserving untouched shapes, then audits grid/typography, flags overflow and numbers that were not in the source, and writes a diff plus a real preview only when a renderer exists. Use when a task provides a starting deck or a paper and asks for a new deck, a revised deck, text edits, slide compression, speaker notes, typography/grid cleanup, or a change log.
---

# Academic deck generation and editing

This Skill has two modes:

- **generate** — build an editable academic deck from a paper/text;
- **edit** — apply an explicit plan to an existing `.pptx`, preserving every
  shape and run that the plan does not touch.

Both modes write a real deck, a change log, a grid/typography audit and a diff.
The starting deck is preserved as `versions/v1_starting.pptx`; a numeric edit
that introduces a number absent from the source is flagged.

## When to use

Use when the input contains:

- a starting `.pptx` and revision instructions; or
- a paper/text and a request for a new deck; or
- both (the Skill chooses edit mode when a deck is present).

Typical triggers: `edit this deck`, `revise the slides`, `shorten slide 3`,
`replace X with Y`, `add speaker notes`, `change the title`, `make an academic
deck`, `compress to 8 slides`, `PPT 修改`, `改稿`, `生成 PPT`.

Do not use for: brand-template adaptation with masters/placeholders (use the
template-adaptation Skill), or inventing results not in the source.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `starting_deck` or data path, optional `edit_plan`, `template`, `slide_count`, contract |
| `/input/task.md` | no | edit instructions or generation brief |
| starting `.pptx` | edit mode | the deck to modify |
| paper/text | generate mode | source content |

Discovery keys: `starting_deck`, `source_deck`, `input_pptx`, `deck_path`,
`deck`; otherwise the first non-template `.pptx`. A `template` file is not used
as the starting deck.

## Outputs

| File | Purpose |
|---|---|
| `deck.pptx` | edited or generated deck |
| `versions/v1_starting.pptx` | byte copy of the starting deck (edit mode) |
| `change_log.json` | every operation: before, after, status, detail |
| `diff.md` | readable before/after table |
| `edit_plan.json` | baseline plan and supported operations |
| `grid_report.json` | slide size, shape geometry, title/body consistency, overflow, off-slide |
| `numeric_check.json` | numbers in the final deck not found in the source text |
| `deck_report.md` | mode, operations, slide audit, limits |
| `outline.json` | generated outline (generate mode only) |
| `preview.pdf` / `preview.png` or `preview_not_rendered.json` | honest rendering status |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty |

## Workflow

### Edit mode

1. Inventory the starting deck:

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage prepare
```

2. Read `edit_plan.json`, `grid_report.json` and `diff.md`. The baseline parses
   simple instructions from `task.md` (`replace "A" with "B"`,
   `shorten slide N to M characters`, `set title of slide N to "..."`,
   `notes to slide N: ...`, `compress`). For anything else, write
   `/app/work/edit_plan.json`:

```json
{
  "operations": [
    {"op": "replace_text", "find": "old", "replace": "new", "slide": 2, "all": true},
    {"op": "shorten_slide", "slide": 2, "max_chars": 90},
    {"op": "set_title", "slide": 1, "text": "Revised title"},
    {"op": "set_notes", "slide": 2, "text": "Presenter note."},
    {"op": "set_bullets", "slide": 3, "bullets": ["First", "Second"]},
    {"op": "delete_slide", "slide": 4},
    {"op": "reorder", "order": [1, 3, 2, 4]},
    {"op": "add_slide", "title": "Backup", "bullets": ["..."], "layout": "content"},
    {"op": "normalize_grid"}
  ]
}
```

3. Finalise:

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage finalize
```

4. Validate:

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

### Generate mode

If no starting deck is present, the Skill extracts a paper (or text), builds an
outline, verifies quotes/numbers (same policy as the paper-to-deck Skill) and
writes an editable deck. The generation log is a single `G001` entry; the grid
report shows whether the default 16:9 grid was used.

## Method and rubric

1. **Preserve first.** Editing operates on a copy. Untouched shapes, masters,
   layouts, notes and formatting are not rewritten. `versions/v1_starting.pptx`
   is the immutable baseline.
2. **Operation semantics.**
   - `replace_text`: per paragraph; preserves the first run's font; records
     before/after; `all=true` replaces all occurrences in the paragraph;
   - `shorten_slide` / `compress`: truncates at a word boundary, adds `…`, drops
     bullets beyond `max_bullets`; never shrinks the font silently;
   - `set_title`: title placeholder or first text shape;
   - `set_notes`: notes text frame;
   - `set_bullets`: replaces the body text, preserving paragraph bullet format;
   - `delete_slide`: removes the slide id and relationship;
   - `reorder`: requires a permutation of `1..N`;
   - `add_slide`: uses the template/layout; title + bullets;
   - `normalize_grid`: repositions title/body to the declared margins.
3. **Grid and typography.** `grid_report.json` records slide size, every text
   shape's geometry, title-left/top values, font families/sizes, overflow risk
   and off-slide shapes. The Skill does not silently shrink fonts to hide
   overflow; it reports it.
4. **Number provenance.** Every number in the final deck must occur in the
   starting deck/source text or in an explicit replacement string. A new number
   is flagged in `numeric_check.json` and `result.uncertainty`.
5. **Content preservation.** Text char counts before/after, and any removal not
   accounted for by the operation log, are reported. A large unexplained
   removal makes the result `partial`.
6. **Diff.** `diff.md` lists each operation with before/after snippets; a reviewer
   can see exactly what changed.
7. **Rendering honesty.** Preview only if a real renderer exists; otherwise
   `preview_not_rendered.json`.
8. **Editable output.** All text remains in text frames; no flattening.

### Quality bar

- Every operation has `applied`, `skipped` or `error` with a reason.
- The deck reopens; slide count matches the log.
- No text shape extends beyond the slide.
- No number without provenance.
- The starting deck is preserved and the diff is complete.

## Failure handling

| Situation | Action |
|---|---|
| No deck and no source | `status: empty` |
| Starting deck unreadable | `status: error`; report exception |
| No operations | deck copied; `applied=0`; disclose no-op |
| Unknown op | `skipped` with reason; do not guess |
| `reorder` not a permutation | `skipped`; keep order |
| `delete_slide` out of range | `skipped` |
| Operation exception | `error`; deck saved without that op |
| Font shrink needed | do not shrink; report overflow |
| New number in edit | flag; require source |
| python-pptx missing | `status: partial`; text plan only |
| No renderer | `preview_not_rendered.json` |

## Limits

- `replace_text` collapses multiple runs in the changed paragraph to one run;
  other paragraphs keep their formatting.
- The Skill does not redesign a deck or apply a brand master (template-adaptation
  Skill).
- Grid/overflow checks are geometric estimates, not a substitute for PowerPoint's
  text layout engine.
- Numeric provenance checks presence, not correctness of the number.

## Minimal synthetic example

The self-test builds a 4-slide starting deck and applies five operations:

- replace `old result` → `updated result`;
- shorten slide 2 to 60 characters;
- add notes to slide 2;
- set the title of slide 1;
- replace `10 mg` → `12 mg` (a new number, flagged).

Result: 5 applied, 1 numeric violation disclosed, untouched slide preserved,
notes present, starting deck preserved. Generation mode produces 6+ slides from
a synthetic text source. See `examples/expected.md`.
