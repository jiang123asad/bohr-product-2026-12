---
name: paper-to-academic-deck
description: Convert a supplied paper PDF (or text) into an academic presentation with page-anchored evidence. It extracts the question, approach, key results, figures/tables and stated limitations, builds one message per slide, verifies every quoted sentence and number against the cited page, writes editable PPTX speaker notes and an evidence map, and states honestly when no renderer is available. Use when a task provides a paper and asks for a conference/seminar deck, a slide outline, a figure/table selection, speaker notes, or a page-level evidence trail.
---

# Paper to academic deck

> 备注（v2）：本版以英文早期版本为底座，面向含模板或起始稿的固定汇报任务。

This Skill reads the actual PDF, not a label. It finds the paper's question,
design, results, figures/tables and limitations, builds a one-message-per-slide
narrative, and refuses to put a number on a slide unless that number occurs on
the page the slide cites. The output is an editable PPTX with notes, a baseline
outline the agent can refine, and an evidence map that a reviewer can audit.

## When to use

Use when the input contains:

- a paper PDF with a text layer, or a text/Markdown paper;
- an audience, duration and/or slide count (optional but preferred);
- a request for a conference/seminar/group-meeting deck, a slide outline,
  figure selection, speaker notes, or an evidence trail.

Typical triggers: `paper to slides`, `conference deck`, `seminar presentation`,
`slide outline`, `speaker notes`, `figure selection`, `paper presentation`,
`论文转 PPT`, `学术汇报`, `组会`.

Do not use for: fabricating results not in the paper, literature search, or
graphic design from a brand template (use the template-adaptation Skill).

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | paper path, `audience`, `duration_min`, `slide_count`, optional template, contract |
| `/input/task.md` | no | audience, time, emphasis, language, slide-count instructions |
| paper PDF/text | yes | actual paper; PDF must have a text layer |

The script discovers the PDF referenced by the case, otherwise the first PDF in
the input directory. A scanned PDF with no text layer yields **no deck**, not a
guessed one.

## Outputs

| File | Purpose |
|---|---|
| `deck.pptx` | editable 16:9 deck (or template size) with speaker notes |
| `outline.json` | slides, roles, messages, bullets, page anchors, verification |
| `outline_template.json` | editable outline for the agent pass |
| `evidence_map.json` | slide → quote → page → numeric verification |
| `speaker_notes.md` | per-slide notes and evidence pages |
| `deck_report.md` | slide map, verification policy, rendering status, limits |
| `extracted_figures.json` | figure label → extracted image path/page (when present) |
| `preview.pdf` / `preview.png` | only when a real renderer exists |
| `preview_not_rendered.json` | reason and checked paths when no renderer exists |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty |

## Workflow

### 1. Prepare the baseline deck

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --stage prepare \
  --work /app/work
```

The baseline extracts pages, sections, captions and figures; builds an outline;
verifies quotes/numbers; writes the PPTX, notes and evidence map.

### 2. Review the outline and evidence

Read `outline.json` and `evidence_map.json`:

- each slide has `role`, `message`, `anchor.page`, `bullets[].quote`,
  `quote_verified`, `numeric_check`;
- a result slide is dropped if its headline number is not on the anchor page;
- a bullet is withheld if its quote or number fails;
- figures are cited by label/page, not replaced by a generated image.

### 3. Edit the narrative

Copy `outline_template.json` to `/app/work/outline.json` and edit only:

- `slides[].message` (one message per slide);
- `slides[].bullets[].text` (keep `quote` and `page` intact);
- `slides[].notes`.

Do not add a number that is not in the paper. The final pass re-verifies every
remaining quote/number against its page.

### 4. Finalise

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --stage finalize \
  --work /app/work
```

### 5. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` checks the deck opens, slide/notes counts, page anchors, evidence
map coverage, numeric-rejection disclosure and preview honesty.

## Method and rubric

1. **Page extraction.** Use PyMuPDF; record page count and extracted characters.
2. **Section detection.** Headings (`Abstract`, `Introduction`, `Methods`,
   `Results`, `Discussion`, `Limitations`, `Conclusion`) and figure/table
   captions with page numbers.
3. **Sentence mining.** Candidate result sentences contain a statistic, a
   comparison, or a result verb; captions are kept separately.
4. **Narrative roles.** title, question, approach, result (1–2), interpretation,
   limitations, takeaways, optional backup. One message per slide.
5. **Source anchors.** Every slide has `anchor.page`; every bullet has a verbatim
   `quote` and page.
6. **Verification.**
   - normalize whitespace;
   - require the quote to be a substring of the anchor page text;
   - extract numeric tokens from the bullet/message and require each to occur on
     that page (with unit/normalization);
   - a failed quote/number → withhold the bullet; a failed result headline →
     drop the slide.
7. **Figures.** Extract the largest embedded image on a figure-caption page to
   `assets/`; if no image is found, cite the figure by label/page and say so.
8. **Editable deck.** Text boxes/placeholders, real bullet formatting, notes,
   footer with `Source: p. N`, page number. Default 16:9; a template keeps its
   own size/master.
9. **No invented results.** The deck cannot add a conclusion, number or figure
   that is not in the source. Generic role headlines (“What question does the
   paper address?”) are allowed; result headlines are source sentences.
10. **Rendering honesty.** A PDF/PNG preview is produced only if LibreOffice (or
    another real renderer) is present. Otherwise `preview_not_rendered.json`
    states the reason and the PPTX is reopened/inspected with python-pptx.

### Quality bar

- 6–12 slides for a 10–15 min talk; one message per slide.
- Every result number has a page anchor and passes verification.
- Speaker notes exist for every slide.
- The evidence map covers every slide and every bullet.
- The deck opens and is editable (no flattened text).

## Failure handling

| Situation | Action |
|---|---|
| No PDF/text | `status: empty`; list searched paths |
| Scanned PDF / no text layer | `status: partial`; no deck; explain |
| Fewer than 3 slides survive | `status: partial`; report which claims failed |
| Figure image not extractable | cite label/page; state no image |
| Template unreadable | build a default deck; record the failure |
| python-pptx missing | `status: partial`; outline/evidence only |
| No renderer | `preview_not_rendered.json`; do not claim a preview |
| Claim quote not found | withhold bullet; disclose count |
| Headline number not found | drop slide; disclose |
| Source has no limitations | say “not stated in the source” |

## Limits

- PDF extraction depends on the text layer; two-column layouts and equations can
  scramble order.
- Quote/number verification checks presence, not scientific correctness.
- The Skill does not perform a literature review or resolve conflicting papers.
- It does not replace the presenter's judgement about emphasis.

## Minimal synthetic example

`examples/mini_case.json` + `examples/mini_paper.txt` (the self-test turns the
text into a PDF at runtime) produce an 8-slide synthetic deck:

- 4 PDF pages, 8 slides;
- story role sequence title → question → approach → 2 results → interpretation →
  limitations → takeaways;
- every result number verified against its page;
- speaker notes on every slide;
- no renderer → `preview_not_rendered.json`.

A blank PDF case returns `partial` with no deck. See `examples/expected.md`.
