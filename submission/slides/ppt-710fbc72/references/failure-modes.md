# Failure modes — template and layout adaptation

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No template | discovery empty | `status: partial`; no deck | invent a master |
| Unreadable template | python-pptx exception | `status: error`; report | rebuild from default |
| No content | no paper/outline/slides | `status: empty` | invent slides |
| Layout lacks body | placeholder scan | textbox fallback; record | skip the slide |
| Theme fonts unreadable | theme XML missing | Calibri fallback; record | silently use Calibri |
| Theme colours unreadable | XML missing | black/white; record | invent brand colours |
| Contrast <4.5 | WCAG calculation | flag; use highest-contrast theme dark | invert brand without disclosure |
| Overflow at 13 pt | height estimate | split continuation slides | shrink below 13 pt |
| Placeholder prompt left | empty placeholder scan | remove unused | leave “Click to add text” |
| Template example slides | existing slide count | ignore content; report count | copy example claims |
| Image/gradient background | fill type unsupported | contrast `unknown`; report | assume white |
| Font unavailable in viewer | font name check | report substitution risk | claim exact rendering |
| python-pptx missing | ImportError | inventory only; `partial` | claim a PPTX |
| No LibreOffice | renderer search | `preview_not_rendered.json` | claim a preview |

## Escalation

- If the template has no usable layout for a role, use a textbox fallback and
  record it; do not import another template.
- If contrast fails after choosing the best theme dark, report it; do not
  introduce a new colour without brand approval.
- If a slide still overflows at 13 pt after splitting, return `partial` and list
  the slide for manual layout.

## Validation failures

`validate.py` exits 1 when:

- a slide layout is not in the template;
- the deck does not open or slide count differs;
- no slide has editable text;
- the content model or layout report is missing;
- a contrast failure/overflow/fallback is not disclosed;
- neither a preview nor a not-rendered record exists;
- the contract changed.
