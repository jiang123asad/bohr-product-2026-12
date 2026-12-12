# academic-template-adapter

Rebuild academic content into a supplied PPTX template: real layouts, theme
fonts/colours, overflow handling, contrast checks and a per-slide layout report.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work
# edit /app/work/content_model.json
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage finalize
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Dependencies: Python 3.10+, `python-pptx`, `lxml`; `PyMuPDF` for paper input.
LibreOffice is optional (preview only).

## Outputs

`deck.pptx`, `template_inventory.json`, `layout_report.json`,
`content_model.json`, `deck_report.md`, preview or `preview_not_rendered.json`,
`result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, method, limits |
| `scripts/run.py` | template inspection, mapping, fitting, contrast |
| `scripts/validate.py` | layout/brand/preview checks |
| `scripts/selftest.py` | synthetic template + content test |
| `scripts/deckcore.py` | PPTX/PDF helpers |
| `scripts/common.py` | shared utilities |
| `references/method.md` | layout scoring, overflow, contrast |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic content and expected result |

## Boundary

Uses the template's layouts, not a redesign. Overflow is geometric, not the
PowerPoint layout engine. Contrast assumes a solid background; image/gradient
backgrounds are reported as unknown. No invented brand assets.
