# Failure modes — deck generation and editing

| Failure | Detection | Response | Never done |
|---|---|---|---|
| No deck and no source | discovery empty | `status: empty` | invent slides |
| Unreadable deck | python-pptx exception | `status: error`; no partial claim | silently rebuild |
| No operations | plan empty | copy deck; `applied=0`; disclose no-op | pretend edits happened |
| Unknown op | op not in supported set | `skipped` + reason | guess intent |
| Bad reorder | not a permutation of 1..N | `skipped`; keep order | drop slides |
| Delete out of range | index check | `skipped` | remove last slide |
| Replacement spans runs | paragraph text match | rebuild paragraph with first run format; log collapse | lose paragraph |
| Font shrink needed | overflow estimate | report; do not shrink | hide overflow |
| Off-slide shape | geometry check | report | move silently |
| New number | numeric provenance | flag; `partial`; uncertainty | delete or round it |
| Large unexplained deletion | char accounting | `partial`; disclose | claim content preserved |
| Template unreadable | exception | default deck; record | claim template applied |
| python-pptx missing | ImportError | text plan only; `partial` | claim a PPTX |
| No LibreOffice | renderer search | `preview_not_rendered.json` | claim a preview |
| Notes missing | per-slide check | warning in validator | claim notes present |

## Escalation

- If an edit introduces a number that is not in the source, do not silently
  accept it; either remove the number or require the agent to add the source
  text through an explicit operation.
- If an operation would delete more than 20% of the deck text without a logged
  reason, return `partial` for review.
- If a starting deck cannot be opened, stop; do not rebuild from the paper and
  call it an edit.

## Validation failures

`validate.py` exits 1 when:

- the deck does not open or slide count differs from `counts.slides`;
- `versions/v1_starting.pptx` is missing in edit mode;
- an applied operation is missing from `change_log.json`;
- the diff or grid report is missing;
- numeric violations are present without an uncertainty statement;
- overflow is present without disclosure;
- neither a preview nor a not-rendered record exists;
- the contract changed.
