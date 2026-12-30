# Expected result — synthetic paper-to-deck fixture

Engineering test only; not a real paper or a scientific result.

## Fixture

`examples/mini_paper.txt` (4 synthetic pages) and `examples/mini_case.json`
(request 8 slides, peer audience, 10 min). The self-test turns the text into a
PDF at runtime; no binary PDF is shipped.

## Expected

| Item | Expected |
|---|---|
| PDF pages | 4 |
| slides | 8 |
| role sequence | title, question, approach, result, result, interpretation, limitations, takeaways |
| result numbers | `23%`, `p = 0.004`, `n = 48` on the cited page |
| bullets verified | all retained bullets |
| rejected bullets | 0–2 depending on extraction; disclosed if >0 |
| speaker notes | every slide non-empty |
| preview | `preview_not_rendered.json` on a machine without LibreOffice |
| deck reopen | slide count matches outline |

## Expected files

`deck.pptx`, `outline.json`, `outline_template.json`, `evidence_map.json`,
`speaker_notes.md`, `deck_report.md`, `preview_not_rendered.json` (or a real
preview), `result.json`.

## Blank-PDF case

A blank page returns:

- `status: partial`;
- `counts.slides == 0`;
- no `deck.pptx`;
- an uncertainty statement that no text layer was available.

## Editing path

Copy `outline_template.json` to `/app/work/outline.json`, change one
`slides[].message`, rerun `--stage finalize`; the new headline appears in the
deck and still passes the numeric policy.
