# Failure modes — paper to academic deck

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No PDF/text | discovery empty | `status: empty`; searched paths | invent a paper |
| Scanned PDF | no text layer | `status: partial`; no deck | OCR silently / guess content |
| Two-column scramble | text order odd | page anchors still exact; report extraction caveat | claim reading order is correct |
| Quote not on page | normalized substring fails | withhold bullet; list in `rejected_bullets` | keep the nicer sentence |
| Number not on page | numeric token check | withhold bullet; drop result slide if headline | round/alter the number |
| No limitations section | heading absent | say “not stated in the source” | invent limitations |
| Figure image not embedded | no image object | cite label/page; report | generate a replacement figure |
| Template unreadable | python-pptx exception | default deck; record failure | claim template applied |
| python-pptx missing | ImportError | outline/evidence only; `partial` | claim a PPTX |
| No LibreOffice | renderer search empty | `preview_not_rendered.json` | claim a rendered preview |
| Outline edit adds a number | final verification | withhold/drop; disclose | accept because the agent wrote it |
| Too few slides | <3 after verification | `partial`; report source too short | pad with generic filler |
| Empty placeholders | after fill | remove empty placeholders | leave “Click to add text” |
| Notes missing | per-slide check | write a role/evidence note | leave blank |

## Escalation

- If the source has no text layer, stop and report. Do not OCR unless the task
  explicitly provides an OCR tool and permits it.
- If a result slide loses its headline, remove the slide rather than weakening
  the claim.
- If a figure is central to the talk but not extractable, keep the citation and
  tell the presenter to add the image manually.

## Validation failures

`validate.py` exits 1 when:

- `deck.pptx` does not open or slide count differs from `outline.slides`;
- a slide has no notes;
- a slide has no page anchor;
- `evidence_map.slides` count differs from the deck;
- a rejected bullet is neither disclosed nor absent from the deck;
- neither a preview nor `preview_not_rendered.json` exists;
- the contract changed.
