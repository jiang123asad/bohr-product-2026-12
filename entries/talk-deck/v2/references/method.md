# Method — paper to academic deck

## 1. PDF extraction

`deckcore.load_pages` opens the PDF with PyMuPDF, records each page's text and
character count, and reports `no_text_layer` when the total is too small. The
Skill never OCRs silently or invents content for a scanned page.

## 2. Section detection

Headings are matched case-insensitively:

```
abstract, introduction, background, methods, materials and methods, results,
discussion, limitations, conclusion, conclusions, references
```

A section starts at a heading and ends at the next heading. Figure/table
captions are detected by `^(Figure|Table)\s+([0-9A-Za-z.-]+)` and assigned to the
page where they occur.

## 3. Sentence mining

- sentence split on `.`, `!`, `?` followed by whitespace and a capital letter;
- discard sentences shorter than 20 characters or longer than 400;
- result candidates contain a number, a comparison word (`increase`, `decrease`,
  `higher`, `lower`, `difference`, `associated`) or a result verb;
- captions are kept separately and never used as result headlines unless they
  contain a numeric result.

## 4. Narrative

Default role order:

```
title, question, approach, result (1–2), interpretation, limitations, takeaways
```

If `slide_count` is given, the builder keeps the mandatory roles and adds/removes
result or backup slides to approach the target. It never adds a slide without a
source anchor.

Each slide has exactly one `message`. A result message is a source sentence
(shortened with an ellipsis only if necessary; the full sentence stays in
`quote`). A generic role headline is allowed only for non-result roles.

## 5. Number and quote verification

Normalization:

- Unicode NFKC;
- collapse whitespace;
- normalize minus signs and thin spaces;
- numeric tokens via `common.numbers_in_text` (handles `%`, `p = 0.004`,
  `n = 48`, `0.35 MPa`, `95% CI 9% to 37%`).

Checks:

1. `quote_norm in page_norm` for the anchor page;
2. every numeric token in the bullet/message occurs in the same page text;
3. if either fails, the bullet is withheld (`verified_bullets` excludes it);
4. if a result headline fails, the slide is dropped.

`verification.rejected_bullets` lists the failures; the report and
`result.uncertainty` disclose the count.

## 6. Figures

For each figure caption page, `extract_figures`:

- enumerates embedded images;
- chooses the largest by pixel area;
- writes it to `assets/` with a stable name;
- records page, label, caption and path.

If no image is found, the slide cites `Figure N` and the page; no generated
image is substituted.

## 7. Deck writing

- default 16:9 (13.333 × 7.5 in); a supplied template keeps its own size/master;
- title 26–28 pt, body 17–18 pt, source 8 pt, page number 8 pt;
- body bullets use real PowerPoint bullets (`a:buChar`);
- notes: role, message, a presenter instruction and evidence pages;
- footer: `Source: p. N · filename`;
- empty placeholders are removed;
- all text remains editable (no text-as-image).

## 8. Preview

`render_preview` searches for LibreOffice (`soffice`), converts to PDF, and
optionally to PNG. If no renderer is found, it writes
`preview_not_rendered.json` with the checked paths and reason. It never reports a
preview that was not produced.

## 9. Determinism

Page order, sentence order and figure selection are deterministic. No random
seed is used. The same PDF and outline produce the same slide order and evidence
map.
