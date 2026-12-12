# Expected result — synthetic deck editing/generation

Engineering test only; not a real deck or scientific result.

## Edit fixture

`examples/mini_case.json` points to a runtime-generated `mini_start.pptx`
(4 slides) and provides 5 operations:

1. replace `old result` → `updated result`;
2. shorten slide 2 to 60 characters;
3. add notes to slide 2;
4. set slide 1 title to `Revised synthetic title`;
5. replace `10 mg` → `12 mg` (a new number).

Expected:

| Item | Expected |
|---|---|
| mode | `edit` |
| starting copy | `versions/v1_starting.pptx` exists |
| applied | 5 |
| numeric violations | 1 (`12 mg` not in source) |
| untouched slide | slide 3 text preserved |
| notes | slide 2 contains the new note |
| preview | `preview_not_rendered.json` without LibreOffice |
| validator | `ok: true` |

## Generation fixture

`examples/mini_source.txt` (synthetic paper) + `slide_count: 6` produce:

- mode `generate`;
- 6+ slides;
- consistent title-left grid;
- speaker notes;
- `outline.json`;
- no fabricated result numbers.

## Expected files

`deck.pptx`, `versions/v1_starting.pptx`, `change_log.json`, `diff.md`,
`edit_plan.json`, `grid_report.json`, `numeric_check.json`, `deck_report.md`,
`preview_not_rendered.json` (or real preview), `result.json`.

## Note on formatting

`replace_text` rebuilds the changed paragraph as one run. This is acceptable for
a clean revision but is disclosed in `change_log.json` and the method notes; it
is not a character-level formatting-preserving editor.
