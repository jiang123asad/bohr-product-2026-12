---
name: research-pdf-structure-parser
description: >-
  Parse a research PDF into an anchored structure of sections, paragraphs,
  captions, tables, equations, figures and references, with 1-based page and
  bbox locators plus a parse-confidence report. Use when a task supplies a paper
  PDF and asks for text extraction, multi-column reading order, section
  hierarchy, table/cell structure, equation and special-character preservation,
  reference parsing, or a machine-readable full-text representation. Triggers:
  PDF 解析, 文献解析, 多栏阅读顺序, 章节结构, 表格解析, 公式提取, 参考文献抽取,
  PDF to structured JSON, layout-aware extraction.
---

# Research PDF structure parser

Turns a paper PDF into a reviewable document model. Every paragraph, caption,
table, equation and reference carries a page anchor and, when the text layer
provides it, a bbox. The Skill never fills an unreadable region with guessed
text: it reports `ocr_required` or a low confidence instead.

## When to use

Use when the input contains a research PDF (or a supplied text extraction of
one) and the request is one of:

- "extract the full text in correct reading order";
- "give me sections and paragraphs with page numbers";
- "parse the tables / equations / figure captions / references";
- "produce structured JSON I can index or translate";
- "tell me which parts of this PDF you could not read".

Do not use for: interpreting what a figure means scientifically (use the
figure-interpretation Skill), translating (use the translation Skill), or
reproducing a method (use the reproduction Skill). This Skill identifies
figures and equations as layout elements; it does not explain them.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | usually | case id, PDF path(s), optional `output_contract`, optional supplied `extracted_text` |
| `/input/task.md` | optional | task-specific instructions |
| `/input/*.pdf` | yes, unless text is supplied | the actual paper(s); multiple PDFs are supported |
| `/input/*.txt` | fallback only | a provided text extraction, used only when the PDF text layer is unreadable |

The case schema varies. `run.py` looks for the document under `pdf`, `pdfs`,
`document`, `documents`, `files`, `materials`, `inputs`, `sources`, `paper` or
`papers`; each may be a string, a list, or a dict with `path`/`file`/`pdf`.
Relative paths resolve against `/input`; if the named file is absent the
script searches `/input` for a file with the same basename. If no path is
declared, every PDF under `/input` is parsed. A path to a single `case.json`
is also accepted as `--input`.

Missing metadata stays `null`. A missing author, DOI or reference year is never
backfilled from memory.

## Outputs

All paths are relative to `/app/output`:

| File | Purpose |
|---|---|
| `result.json` | full result: documents, counts, sections, paragraphs, captions, tables, equations, figures, references, page anchors, confidence, evidence, uncertainty, missing, sources, contract |
| `document.json` | the complete parsed document model (per document when several) |
| `document.md` | human-readable reading-order stream with page markers |
| `tables.json` | every table with rows, header, bbox and structure confidence |
| `references.json` | reference entries with page/bbox and any DOI/year literally present |
| `confidence.json` | component scores, per-page text-layer status and issues |
| `paragraphs.csv` | one row per paragraph: id, page, section, bbox, text preview |

For one document the same fields are also exposed at the top level of
`result.json` (`sections`, `paragraphs`, `tables`, `equations`, `references`,
`page_anchors`, `parse_confidence`) so that simple output contracts work.

## Workflow

The evaluator installs the package as `/skills/weekly-skill`. If it is installed
elsewhere, substitute that path.

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Parse and write the baseline result

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work
```

This is the only required command. It always writes a complete `result.json`,
even when the PDF is encrypted, has no text layer, or only a supplied text
extraction exists.

### 2. Inspect the confidence report and the unresolved items

Read `/app/output/confidence.json` and `result.json:uncertainty` /
`result.json:missing`. If `parse_confidence.score < 0.55` or an issue says
`sparse_text_layer`, check whether the pages are scans. Do not "repair" the
text by retyping content from memory; report the gap.

### 3. Optional focused re-check

```bash
python "$SKILL_DIR/scripts/validate.py" \
  --input /input \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit code 0 means no structural errors. Warnings about paragraphs outside a
section or low confidence are review prompts, not reasons to delete evidence.

### 4. Self-test

```bash
python "$SKILL_DIR/scripts/selftest.py"
```

Expected: `SELF-TEST PASS`. The test generates a synthetic two-column PDF at
runtime, so no binary fixture is shipped.

## Method and rubric

### Reading order

1. Page furniture is removed from the body stream. A block is furniture when
   it sits in the top 8.5% or bottom 8% of the page **and** is either a page
   number or a normalized string repeated on at least 30% of pages (minimum 2).
   Furniture is preserved in `page_furniture`, never mixed into paragraphs.
2. Blocks wider than 62% of the page width are treated as full-width
   separators (title, abstract, wide figure, wide table). They split the page
   into horizontal bands.
3. Inside a band, block left edges are clustered with a gap threshold of
   `max(18 pt, 10% of page width)`. Clusters are ordered left to right and
   blocks inside a cluster top to bottom. This is the two/multi-column rule.
4. Lines inside a block become paragraphs when the vertical gap exceeds 1.25
   line heights, or when the previous line ends a sentence and the next starts
   uppercase after a visible gap. End-of-line hyphenation is joined only when
   the continuation starts lowercase.

This is a layout heuristic, not a claim of perfect column detection. Pages with
ambiguous boundaries are counted in the confidence report.

### Sections and headings

A block is a heading when any of these holds:

- its normalized text is a known section name (`abstract`, `introduction`,
  `methods`, `materials and methods`, `results`, `discussion`, `conclusion`,
  `references`, `acknowledgements`, `appendix`, `摘要`, `引言`, `方法`, `结果`,
  `讨论`, `结论`, `参考文献`, ...);
- it matches `^\d+(\.\d+){0,3}\.?\s+Title` and has at most four digits;
- its maximum span size is at least body size + 1.2 pt and at least 35% of its
  characters are bold, and it does not end with a sentence terminator;
- it is at least 75% bold, at most 70 characters, and has no terminal period.

Level = number of dotted components for numbered headings, otherwise 1 for
known names, 2 for size >= body + 1.2, 3 otherwise. The first large heading in
the top 30% of page 1 is treated as the paper title, not as a section.

Abstract text is attached to the `Abstract` section when that heading exists.
If no abstract heading exists, `abstract` stays `null`.

### Captions, figures and tables

- Caption pattern: `Figure|Fig.|Table|Scheme|Chart|Plate` + a number, at the
  start of a block. `label`, `number` and full verbatim `text` are kept.
- Figure regions come from raster image blocks and from clusters of at least
  three vector drawing rectangles larger than 12% x 8% of the page. A caption
  is associated with the nearest region above or below within 220 pt that
  shares horizontal overlap. Association is recorded as `caption_of`; an
  unresolved association stays `null`, never a guess.
- Tables use PyMuPDF's table finder when available. A table is accepted only
  with >= 2 rows, >= 2 columns and >= 4 non-empty cells. Otherwise a
  conservative ruled-line heuristic may produce a 1-column table with
  `structure_confidence: 0.3`. Rows are padded to a rectangle; an empty cell is
  `""`, not invented content.
- Every table has `n_rows`, `n_cols`, `header`, `empty_cells`, `bbox`, and
  `structure_method`.

### Equations

A line is an equation candidate when it contains a relation/math character and
either (a) ends with an equation number `(n)` and is shorter than 200
characters, or (b) is centered within 10% of page width, shorter than 160
characters, has no terminal sentence punctuation and fewer than 18 words.
Output includes `number`, verbatim `text`, page, bbox and confidence.

`latex` is `null` unless the source actually carries LaTeX. The Skill does not
"reconstruct" a formula from a lossy text layer, because that would invent
superscripts and fraction structure. The note states this explicitly.

### References

Reference mode starts at a `References`/`Bibliography`/`参考文献` heading and
ends at the next heading. Each entry keeps verbatim text, page, bbox, the
printed index when present, and a DOI/year only if the characters occur in the
entry. Author-year or numeric styles are not converted into a citation graph.

### Parse confidence

```
score = 0.34*text_layer + 0.22*anchor_coverage + 0.20*structure
      + 0.12*reading_order + 0.12*character_cleanliness
```

- `text_layer = min(1, chars_per_page / 1200)`;
- `anchor_coverage` = fraction of paragraphs with a bbox;
- `structure` = 0.45*heading coverage + 0.25*caption coverage + 0.15 if
  references exist + 0.15 if tables or equations exist;
- `reading_order` loses 0.12 per page with two or more blocks near the column
  boundary;
- `character_cleanliness` penalizes U+FFFD and control characters.

Thresholds: `>= 0.70` is a normal parse; `0.55–0.70` is usable but flagged;
`< 0.55` sets status `partial`. A PDF with no text layer and no supplied
extraction is `partial` with `ocr_required` and zero body paragraphs. The score
is **not** a word-accuracy metric and must not be reported as one.

### Contract handling

`output_contract` is copied verbatim. Recognized keys (`sections`,
`paragraphs`, `tables`, `equations`, `figures`, `references`, `captions`,
`title`, `authors`, `abstract`, `page_anchors`, `parse_confidence`) are filled;
unknown keys become `null` and are listed in
`contract_compliance.unmapped`.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` absent but PDFs present | Parse the PDFs, `case_id: "unknown-case"`, note the missing case file. |
| No PDF and no text | `status: "empty"`, empty lists, no invented document. |
| Encrypted / unreadable PDF | Report backend error, `status: "partial"`, no body text unless a supplied extraction exists. |
| Scanned PDF, no text layer | `ocr_required`; parse nothing; do not run OCR silently. |
| Supplied `extracted_text` present and PDF unreadable | Use it, set `backend: provided_text_fallback`, drop bbox, cap confidence at 0.4, disclose in `uncertainty`. |
| Multiple PDFs | Parse each into `documents`; per-document artifacts are prefixed `doc-01_`, `doc-02_`. |
| Table finder unavailable | Use the ruled-line heuristic or leave `tables: []`; never fabricate cells. |
| Conflicting metadata (PDF title vs first-page title) | Keep both: `metadata.title` and extracted `title`; note the difference. |
| Output contract unknown keys | Set `null`, list in `contract_compliance.unmapped`. |
| Validator reports a structural error | Fix the parse or the recorded anchor; do not delete the failing item to silence the check. |

## Limits

- No OCR engine is bundled. Scanned pages require a supplied text extraction
  or an external OCR step.
- No LaTeX/PDF formula reconstruction; equations are anchored text elements.
- Table structure depends on ruling lines or PyMuPDF's detector; borderless
  tables may be missed and are reported as missing rather than guessed.
- Reading order is heuristic; complex nested layouts, sidebars and rotated
  text can be misordered and lower the confidence score.
- Footnote detection uses position and font size; it can confuse small-print
  figure labels at the page bottom.
- Page coordinates are PDF points at 72 dpi, origin top-left. They are not
  screen pixels.
- No claim of benchmark accuracy. The confidence report is an internal
  consistency signal, not a validated accuracy measure.

## Minimal example (synthetic, not a formal case result)

```bash
python "$SKILL_DIR/scripts/run.py" \
  --input "$SKILL_DIR/examples/mini_case.json" \
  --out /tmp/mini_pdf_out \
  --work /tmp/mini_pdf_work
```

`examples/mini_case.json` is labelled **SYNTHETIC EXAMPLE — NOT A FORMAL CASE
ANSWER**. It supplies a short text extraction (no binary PDF) with a title,
abstract, four sections, one caption, one unruled table-like block and two
references. Expected shape: `status: "partial"` because there is no page
geometry; sections and 13 paragraph blocks are produced; captions and two
references are found; tables/equations are empty; `parse_confidence` <= 0.4 and
the uncertainty list names `provided_text_no_original_page_geometry`. See
`examples/expected.md`. The formal cases use real PDFs and are parsed by the
same code path.

## Files

```
SKILL.md
scripts/run.py                 parser and artifact writer
scripts/validate.py            independent structural validator
scripts/selftest.py            synthetic end-to-end test (generates a PDF)
scripts/reading_common.py      shared PDF/IO/validation helpers
references/method.md           reading-order, structure and confidence rules
references/output-contract.md  field-by-field schema
references/failure-modes.md    empty/scan/encrypted/contract handling
examples/mini_case.json        synthetic text-only input
examples/expected.md           synthetic expected output, clearly marked
```

Version 1.0.0. Python 3.10+. Optional: PyMuPDF (preferred) or pypdf, and
`pdftotext`/`pdftoppm` from Poppler. Standard library works for text-only input.
