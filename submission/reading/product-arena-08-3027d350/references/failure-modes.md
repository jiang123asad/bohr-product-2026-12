# Failure modes

The parser distinguishes **empty**, **unreadable**, **partial** and **error**.
It never converts a failure into fabricated content.

## Empty input

| Situation | Result |
|---|---|
| `/input` has no PDF, no text and no `extracted_text` | `status: "empty"`; all document lists empty; `missing` names the absent document |
| `case.json` absent but PDFs exist | parse PDFs; `case_id: "unknown-case"`; uncertainty says the case file was absent |
| case lists a path that does not exist | basename search under `/input`; if still absent, source marked `missing`, no document fabricated |

## Unreadable PDF

| Situation | Detection | Action |
|---|---|---|
| Encrypted | PyMuPDF `is_encrypted` or open error | `backend` error note; `status: partial`; no body text |
| Damaged / truncated | backend raises | try next backend; if all fail, `status: partial`, source `status: ok` with hash but document error recorded |
| Scanned, no text layer | < 120 chars/page | if supplied text exists, use it (`provided_text_fallback`); else `ocr_required`, zero paragraphs, `status: partial` |
| Fonts produce U+FFFD / control chars | character cleanliness component | lower confidence; issue `replacement_or_control_characters` |
| Rotated page | coordinates rotated relative to text | parsed as reported; ordering risk in uncertainty |

**Never** run OCR implicitly. OCR output would be a new, fallible source that
must be labelled. The Skill reports the need and stops.

## Supplied text fallback

Used only when the PDF text layer is sparse (< 120 chars/page) or a non-PDF text
file is the only document.

- `backend: "provided_text_fallback"` or `"text_file"`;
- all bboxes are `null`;
- confidence capped at 0.40;
- uncertainty names `provided_text_no_original_page_geometry`;
- `page_anchors` reports `bbox_available: false`;
- no page count or page-image claims are made.

## Partial structures

| Situation | Behaviour |
|---|---|
| No heading detected | `sections: []`; paragraphs still produced with `section: null`; issue `no_sections_detected`; status `partial` if score < 0.55 |
| Caption without figure/table | `caption_of: null`; caption retained |
| Table without ruling lines | either omitted (missing) or 1-column heuristic with confidence 0.3; cells are not guessed |
| Equation without number | included with `number: null`, lower confidence |
| Reference list not found | `references: []`; `missing` records it; no citation graph invented |
| Two-column ambiguity | `reading_order` component lowered; issue counts pages |
| Duplicate paragraph id | impossible by construction (`p0001`...); validator catches regressions |

## Conflicting evidence

| Conflict | Resolution |
|---|---|
| PDF metadata title vs first-page title | both retained (`metadata.title`, extracted `title`); no silent overwrite |
| Two captions claim the same figure | first by page/position wins; second keeps `caption_of: null`; both texts retained |
| Table bbox overlaps body text | body block excluded if > 45% of its area is inside the table; if only partial, both retained and a warning is possible |
| Reference entry has printed index 3 twice | both kept; `index` copies the printed value; no renumbering of the source |

## Contract problems

| Situation | Action |
|---|---|
| `output_contract` is a dict | copied verbatim; recognized keys filled; unknown keys `null` + `unmapped` |
| `output_contract` is a list | same, each list item treated as a key |
| Contract names `full_text` | aliased to `documents` (list of document models) |
| Contract expects a field the parser cannot produce | `null` + `unmapped`; `summary` and `uncertainty` explain |

## Permission / tool failures

| Situation | Action |
|---|---|
| No PDF backend installed | try text file or supplied extraction; `backend: "unavailable"`; explain in `uncertainty` |
| `pdftotext` present but fails | record stderr excerpt; try next backend |
| Output directory not writable | `run.py` exits non-zero with the path and OS error; no partial JSON claimed |
| Timeout while parsing a huge PDF | per-file work is bounded by page iteration; if a backend hangs, the process is killed by the harness; re-run with a smaller page range (not implemented as a CLI flag) |

## Validation failures

`validate.py` exits 1 on structural errors. Fix the structure or the recorded
anchor; do not delete the failing paragraph/table to make the report green.
Warnings (paragraphs outside a section, low confidence, unusual counts) are
review prompts and do not fail the run.

## Honest status matrix

| Text layer | Structure | Confidence | Status |
|---|---|---|---|
| yes | sections + paragraphs | >= 0.55 | `ok` |
| yes | few/no sections | < 0.55 | `partial` |
| no | supplied text | capped 0.40 | `partial` |
| no | nothing | 0 | `partial` + `ocr_required` |
| no document | — | — | `empty` |
| backend/path error | — | — | `error` or `partial` with error note |
