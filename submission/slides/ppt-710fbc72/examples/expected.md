# Expected result — synthetic template adaptation

Engineering test only; not a real template or scientific result.

## Fixtures

- `examples/mini_case.json` — template path, 6-slide content model.
- `examples/mini_content.json` — title, question, approach, result,
  limitations, takeaways.
- The self-test builds `mini_template.pptx` at runtime with a 16:9 size, custom
  theme fonts (`Georgia`/`Verdana`), a brand accent colour and a light master
  background. No binary template is shipped.

## Expected

| Item | Expected |
|---|---|
| template layouts | ≥4 |
| theme major font | `Georgia` |
| theme minor font | `Verdana` |
| theme colours parsed | ≥8 |
| slides | 6 |
| layouts from template | 6/6 |
| contrast computed | every slide |
| contrast failures | 0 |
| placeholder fallbacks | 0 |
| preview | `preview_not_rendered.json` without LibreOffice |
| validator | `ok: true` |

## Missing-template case

Same content, no `.pptx` template:

- `status: partial`;
- no `deck.pptx`;
- uncertainty says template adaptation cannot be performed.

## Expected files

`deck.pptx`, `template_inventory.json`, `layout_report.json`,
`content_model.json`, `deck_report.md`, `preview_not_rendered.json` (or real
preview), `result.json`.

## Mapping expectation

The title slide uses a layout with center-title/subtitle; content slides use a
title+body layout. The report lists the actual layout names, which depend on the
template's own naming.
