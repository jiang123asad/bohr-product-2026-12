---
name: academic-template-adapter
description: Rebuild academic content into a supplied PowerPoint template/master. It inventories masters, layouts, placeholders, theme fonts and theme colours; maps each content role to a real layout; fills placeholders with the theme typography; checks overflow against a readable font-size floor; computes WCAG contrast against the resolved background; splits rather than shrinks when necessary; and writes a per-slide layout report. Use when a task provides a .pptx template and a paper/outline and asks for brand-compliant slides, master/layout application, placeholder mapping, overflow/contrast checks, or a layout audit.
---

# Academic template and layout adaptation

This Skill does not restyle a deck with an ad-hoc palette. It opens the supplied
`.pptx` as the template, reads its masters, layouts, placeholders, theme fonts
and theme colours, and rebuilds the content into those layouts. Every slide in
the layout report says which layout and placeholders were used, what font size
was chosen, whether the text overflowed, and what the contrast ratio is.

## When to use

Use when the input contains:

- a `.pptx` template/master with brand layouts, fonts and colours;
- content as a paper, text, outline JSON or `case.slides`;
- a request to apply the template, map content to placeholders, fix layout,
  check overflow/contrast, or produce a layout audit.

Typical triggers: `apply this template`, `use the master`, `brand-compliant
slides`, `layout adaptation`, `placeholder mapping`, `overflow`, `contrast`,
`模板套用`, `母版`, `版式`, `品牌规范`.

Do not use for: editing an existing deck without a template (use the
generation/editing Skill), or inventing brand assets that are not in the
template.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `template` path, content (`content_model`, `slides`, paper path), contract |
| `/input/task.md` | no | audience, emphasis, layout constraints |
| template `.pptx` | yes | masters/layouts/theme to inherit |
| content | yes | outline JSON, paper PDF/text, or `slides` list |

Template discovery: `template`, `template_path`, `pptx_template`, `master`, then
the first `.pptx` whose name contains `template` or `master`.

## Outputs

| File | Purpose |
|---|---|
| `deck.pptx` | content rebuilt into the template's layouts |
| `template_inventory.json` | masters, layouts, placeholders, theme fonts/colours, size, existing slides |
| `layout_report.json` | per-slide layout, placeholders, font size, overflow, contrast, splits, fallbacks |
| `content_model.json` | the exact content used (outline or case slides) |
| `deck_report.md` | human-readable mapping, brand rules, limits |
| `preview.pdf` / `preview.png` or `preview_not_rendered.json` | honest rendering status |
| `result.json` | case id, status, contract fields, counts, evidence, uncertainty |

## Workflow

### 1. Inspect the template

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work
```

Read `template_inventory.json`:

- slide size, master count, layout count;
- each layout's placeholders (type, name, geometry);
- theme major/minor font;
- theme colours (`dk1`, `lt1`, accent1..6, etc.);
- existing example slides in the template (their content is not reused).

### 2. Review the mapping

Read `layout_report.json` and `deck_report.md`:

- which layout each role received (`title`, `content`, `section`, `picture`);
- which placeholders were filled or why a textbox fallback was needed;
- font size used and overflow before/after;
- contrast ratio and background source;
- continuation slides when text could not fit at the 13 pt floor.

### 3. Refine the content model

Copy `content_model.json` to `/app/work/content_model.json` and edit
`slides[].message`, `slides[].bullets[].text`, `slides[].notes`. Keep the
`anchor` fields. Rerun:

```bash
python /skills/weekly-skill/scripts/run.py ... --stage finalize --work /app/work
```

### 4. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json \
  --result /app/output/result.json \
  --out /app/output
```

`validate.py` checks that every slide uses a template layout, theme fonts are the
only explicit fonts, contrast/overflow/fallback decisions are disclosed, the
content model exists, and the preview is honest.

## Method and rubric

1. **Template is the source of truth.** Create `Presentation(template)`, use its
   `slide_layouts`; do not import a foreign master or replace the theme.
2. **Layout scoring.** For each content role, score layouts by placeholder
   types, name hints and usable area:
   - title → center/title + subtitle;
   - content → title + body/object;
   - section → section header;
   - picture → picture placeholder.
3. **Placeholder mapping.** Fill the title/subtitle/body placeholders. If a
   required placeholder is absent, add a textbox inside the content margins and
   record `placeholder_fallback`.
4. **Brand typography.** Title uses the theme major font; body/source uses the
   theme minor font. Do not substitute an unrelated font silently; record the
   theme font and any fallback.
5. **Brand colour.** Text colour is the theme dark colour with the highest WCAG
   contrast against the resolved background. No ad-hoc palette is introduced.
6. **Overflow.** Estimate required height at the base size; reduce by 1 pt to a
   floor of 13 pt; if it still overflows, split across continuation slides with
   the same layout and title `(cont.)`. Never shrink below 13 pt.
7. **Contrast.** Resolve background from slide → layout → master → theme `lt1`.
   Compute WCAG contrast; body text should be ≥4.5:1, large title ≥3:1. Flag
   failures; do not silently invert brand colours.
8. **Empty placeholders.** Remove unused empty placeholders except date/footer/
   slide-number; fill the slide number when the layout has one.
9. **Source anchor.** Add a small `Source: p. N` line in the template's minor
   font and dark colour; keep it inside the margin.
10. **Audit.** `layout_report.json` records every decision, including fallback,
    split, contrast failure and overflow.

### Quality bar

- Every slide's layout name exists in the template.
- All explicit fonts are the theme major/minor fonts.
- No text below 13 pt; overflow either fits or is split.
- Contrast is computed per slide, with the background source named.
- Placeholder fallbacks and existing template slides are disclosed.

## Failure handling

| Situation | Action |
|---|---|
| No template | `status: partial`; no deck; explain |
| Template unreadable | `status: error`; report exception |
| No content | `status: empty` |
| Layout lacks a body placeholder | textbox fallback; record |
| Theme fonts unreadable | default Calibri; record the failure |
| Theme colours unreadable | black/white fallback; record |
| Contrast <4.5 | flag; choose the highest-contrast theme dark; do not invent a brand colour |
| Overflow at 13 pt | split; record continuation |
| Template has example slides | ignore their content; report the count |
| python-pptx missing | `status: partial`; inventory only |
| No renderer | `preview_not_rendered.json` |

## Limits

- The Skill uses the template's layouts but does not redesign the master.
- Theme font availability depends on the viewer; substitution is reported.
- Overflow is geometric, not the PowerPoint layout engine.
- Contrast assumes a solid background; image/gradient backgrounds are reported as
  unknown.
- It does not generate brand assets or logos that are not already in the template.

## Minimal synthetic example

The self-test builds a 16:9 template with custom layouts, theme fonts
`Georgia`/`Verdana` and a brand accent colour, then adapts a 6-slide content
model:

- 6 slides, all using template layouts;
- theme major/minor fonts read and used;
- 13 theme colours parsed;
- contrast computed for every slide, no failure;
- preview honest (no LibreOffice);
- a request with no template returns `partial`, no deck.

See `examples/expected.md`.
