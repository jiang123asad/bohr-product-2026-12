# Method: layout-aware PDF parsing

This document records the decision rules behind `scripts/run.py`. The rules are
ordered by priority; when two apply, the earlier one wins.

## 1. Backend selection

| Priority | Backend | What it gives | When used |
|---|---|---|---|
| 1 | PyMuPDF | bboxes, font size, flags, vector drawings, table finder, page render | import succeeds and page text is non-empty |
| 2 | pypdf | text only, no bbox | PyMuPDF missing or yields no text |
| 3 | `pdftotext -layout` | text with visual spacing, no bbox | both Python backends unavailable or empty |
| 4 | supplied text | the case's `extracted_text` / sidecar `.txt` | PDF text layer < 120 chars/page |

`backend` is written into every document. A bbox-based confidence is only
possible for PyMuPDF; other backends use `bbox: null` and cap confidence.

## 2. Page furniture

Candidate: block bottom <= 8.5% page height (header) or top >= 92% page height
(footer).

Removed from body if either:

- normalized text matches a page-number pattern
  (`^\s*(page\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?\s*$`); or
- the digit-normalized text repeats on at least `max(2, ceil(0.30 * pages))`
  pages.

Each removal is logged with `position`, `reason` and bbox. Furniture remains
available for audit but is never concatenated into a paragraph.

## 3. Reading order

```
page blocks (text only, furniture removed)
  -> bands: a block wider than 0.62 * page_width is a separator
  -> per band: cluster block.x0 with gap > max(18pt, 0.10 * page_width)
  -> clusters sorted by min x0 (left to right)
  -> blocks inside cluster sorted by y0 then x0
```

Rationale: in a two-column paper the left column starts near the left margin
and the right column starts near the page midline; the gap between their x0
values is far larger than indentation noise. Full-width abstracts, titles and
wide figures span both columns and must not be interleaved with either column.

Ambiguity signal: a page with two or more blocks whose x0 lies within 6% of the
page centre is counted in `reading_order` and lowers the score by 0.12 each.

## 4. Heading and section rules

Evaluation order:

1. text is a known section name (case-insensitive, trailing `:`/`.` removed);
2. text matches `^\d+(\.\d+){0,3}\.?\s+Title` with at most four digits;
3. max span size >= body + 1.2 and bold-char ratio >= 0.35 and no terminal
   `.`/`。`/`;`;
4. bold-char ratio >= 0.75, <= 70 characters, no terminal period.

Rejected: blocks longer than 160 characters, more than 22 words, more than two
lines, or with more than four digits (to avoid numbered table rows).

Levels: dotted number depth for rule 2; 1 for rule 1; 1/2/3 by font size for
rules 3–4. A heading opens a section and closes all sections at the same or
deeper level. Paragraphs receive `section_id` and the full `section_path`.

Title: the first heading on page 1 within the top 30% of the page, shorter than
300 characters, is treated as the title block and not as a section. PDF
metadata `title` wins if present; the extracted candidate is kept separately in
`document.title`.

## 5. Paragraph segmentation

Within a block, a new paragraph starts when:

- the vertical gap to the previous line exceeds 1.25 median line heights; or
- the previous line ends with `. ! ? 。 ！ ？ : ;` and the next line starts with
  an uppercase letter after a gap of at least 0.55 median line heights.

Hyphen joining: if a line ends with `-` and the next line starts lowercase, the
hyphen is removed and the parts are joined without a space. Otherwise lines are
joined with one space. This preserves the printed words and avoids the common
"column split mid-word" artifact.

## 6. Captions and figures

Caption regex:

```
^(Supplementary\s+)?(Figure|Fig\.?|FIGURE|Table|TABLE|Scheme|Chart|Plate)\s*
([A-Za-z]?\d+(?:[.\-]\d+)?[a-zA-Z]?)\s*[.:|—\-]?\s*
```

`kind` is `table` for Table/TABLE, otherwise `figure`. Caption text is stored
verbatim (normalized whitespace only).

Figure regions:

- raster image blocks larger than 30 x 30 pt;
- clusters of at least three vector drawing rectangles, union area at least
  12% x 8% of the page, merged when their bounding boxes overlap by more than
  50% of the smaller area.

Association: nearest region above or below within 220 pt with positive
horizontal overlap. If no region qualifies, `caption_of: null`. The parser does
not assume every caption has a detectable figure.

## 7. Tables

Accepted table if: >= 2 rows, >= 2 columns, >= 4 non-empty cells.
PyMuPDF's `find_tables()` supplies the cell grid; each row is padded with `""`
to the maximum width. `structure_confidence: 0.85`.

Fallback: consecutive text lines with at least one x-gap > 12 pt across >= 3
rows become a 1-column table with `structure_confidence: 0.3`. A 1-column
fallback is a line list, not a real cell grid, and the output says so.

Body text whose bbox overlaps a table or figure region by more than 45% of the
block area is excluded from paragraphs, so table cells do not appear twice.

## 8. Equations

A line is an equation when it contains `= ≈ ≤ ≥ < > ± × ÷ ∑ ∫ √ ∂ ∇` or a Greek
letter, and either:

- ends with `(n)` / `[n]` and is < 200 characters; or
- is centered within 10% of page width, < 160 characters, does not end with
  `. 。`, and has < 18 words.

Output: `number`, `text` (verbatim), `linear_text`, `bbox`, `page`, `section`,
`confidence` (0.9 numbered+centered, 0.65 centered, 0.45 otherwise),
`latex: null`, `latex_source: "not_available_in_pdf"`.

**Why no LaTeX guess:** PDF text extraction linearizes superscripts,
subscripts, fractions and radicals. Converting `cm2` into `cm^2` or `a/b` into
`\frac{a}{b}` without evidence changes the mathematical object. The Skill
therefore leaves `latex: null` and states that reconstruction was not attempted.

## 9. References

Reference mode begins at a heading whose text is `references`, `bibliography`
or `参考文献`, and ends at the next heading. Each paragraph in that section is
one entry. A leading `[n]`, `(n)` or `n.` supplies `index`. `doi` and `year` are
filled only from a regex match on the entry text; absent values stay `null`.
No citation graph, no author disambiguation, no external lookup.

## 10. Confidence rubric

```
text_layer       = min(1, chars_per_page / 1200)
anchor_coverage  = paragraphs_with_bbox / paragraphs
structure        = min(1, 0.45*min(1, sections/5) + 0.25*min(1, captions/3)
                         + 0.15*(references present) + 0.15*(tables or equations))
reading_order    = max(0.5, 1 - 0.12 * ambiguous_pages)
cleanliness      = max(0.4, 1 - 20 * bad_chars / max(1, total_chars))
score = 0.34*text_layer + 0.22*anchor + 0.20*structure + 0.12*order + 0.12*clean
```

Status:

| Score | Status | Meaning |
|---|---|---|
| >= 0.55 and text exists | `ok` | usable baseline, review uncertainty |
| < 0.55 and text exists | `partial` | layout or structure is unreliable |
| no text, supplied extraction | `partial` | text exists but page geometry is absent |
| no text, no extraction | `partial` | `ocr_required`, zero body paragraphs |
| no document | `empty` | nothing to parse |
| case/file unreadable | `error` | path and reason recorded |

The score measures internal consistency (text density, anchors, structure), not
word accuracy. It must not be presented as an accuracy percentage.

## 11. Boundary cases

- **Two columns with a wide abstract:** abstract is a full-width band, so it is
  read before both columns.
- **Table that spans two columns:** its bbox covers body blocks from both
  columns; those blocks are removed if more than 45% of their area overlaps.
- **Caption above a table:** association searches both directions, so table
  captions above and figure captions below both work.
- **Reference entries merged into one block:** line-gap splitting may produce
  several entries; if only one paragraph exists, it is kept as one entry rather
  than split on punctuation (which would cut journal names).
- **Rotated page:** PyMuPDF reports rotated coordinates; the parser does not
  rotate them back, and the confidence report flags an ordering risk.
