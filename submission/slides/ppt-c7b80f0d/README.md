# paper-to-academic-deck

A paper-to-PPT Skill with page-anchored evidence and honest rendering.

## Run

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare --work /app/work
# edit /app/work/outline.json
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage finalize --work /app/work
python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output
```

Dependencies: Python 3.10+, `python-pptx`, `PyMuPDF` for PDF extraction.
`Pillow` is optional for figure extraction. LibreOffice is optional; without it,
no PDF/PNG preview is produced.

## Outputs

`deck.pptx`, `outline.json`, `outline_template.json`, `evidence_map.json`,
`speaker_notes.md`, `deck_report.md`, `extracted_figures.json` (when figures are
found), `preview.pdf`/`preview.png` or `preview_not_rendered.json`, `result.json`.

## Files

| File | Role |
|---|---|
| `SKILL.md` | interface, workflow, verification policy, limits |
| `scripts/run.py` | extraction, outline, verification, deck writing |
| `scripts/validate.py` | deck/evidence/preview checks |
| `scripts/selftest.py` | synthetic PDF end-to-end test |
| `scripts/deckcore.py` | PDF/PPTX helpers |
| `scripts/common.py` | shared utilities |
| `references/method.md` | section detection, verification, layout |
| `references/output-contract.md` | artifact schema |
| `references/failure-modes.md` | failure handling |
| `examples/` | synthetic paper and expected result |

## Boundary

Scanned PDFs without a text layer produce no deck. Verification checks presence
of quotes/numbers, not scientific correctness. The Skill does not search
literature or invent missing figures.
