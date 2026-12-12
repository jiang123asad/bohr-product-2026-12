# academic-deck-generator-editor

Generate a paper deck, or edit an existing PPTX with a reversible operation log.

## Run

```bash
# edit mode (case points to a .pptx)
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage prepare
# edit /app/work/edit_plan.json
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage finalize
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

For generation, omit the starting deck; the Skill uses a paper/text source.

Dependencies: Python 3.10+, `python-pptx`; `PyMuPDF` for PDF generation input.
LibreOffice is optional (preview only).

## Outputs

`deck.pptx`, `versions/v1_starting.pptx` (edit), `change_log.json`, `diff.md`,
`edit_plan.json`, `grid_report.json`, `numeric_check.json`, `deck_report.md`,
`outline.json` (generate), `preview.*` or `preview_not_rendered.json`,
`result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, operations, workflow, limits |
| `scripts/run.py` | edit/generate engine |
| `scripts/validate.py` | deck/change/grid/number checks |
| `scripts/selftest.py` | synthetic edit + generation test |
| `scripts/deckcore.py` | PPTX/PDF helpers |
| `scripts/common.py` | shared utilities |
| `references/method.md` | operation semantics and audits |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic source and expected result |

## Boundary

`replace_text` collapses runs in the changed paragraph; it does not preserve
per-character formatting inside that paragraph. The Skill does not redesign a
deck or apply a brand master; overflow checks are geometric estimates.
