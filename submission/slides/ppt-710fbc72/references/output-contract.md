# Output contract — template and layout adaptation

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`. Recognized contract keys
are aliased at the top level.

## `deck.pptx`

- every slide uses a layout from the supplied template;
- title/body use the theme major/minor fonts;
- text remains editable;
- empty placeholders removed except date/footer/slide number;
- source anchor on content slides.

## `template_inventory.json`

```json
{
  "path": "template.pptx",
  "slide_width_in": 13.333,
  "slide_height_in": 7.5,
  "masters": 1,
  "layouts": [
    {"index": 0, "name": "Title Slide",
     "placeholders": [{"idx": 0, "type": "CENTER_TITLE", "name": "Title 1",
                       "left": 0.6, "top": 0.45, "width": 12.1, "height": 0.9}]}
  ],
  "theme": {"major_font": "Georgia", "minor_font": "Verdana",
            "colors": {"dk1": "#000000", "lt1": "#FFFFFF"}},
  "existing_slides": 0
}
```

## `layout_report.json`

```json
{
  "template": {"path": "...", "slide_width_in": 13.333, "masters": 1},
  "layouts": [...],
  "theme": {...},
  "slides": [
    {"n": 1, "role": "title", "layout": "Title Slide",
     "placeholder_fallback": [], "font_size": 30,
     "overflow_before": "low", "overflow_after": "low",
     "contrast_ratio": 15.2, "background": "#EAF4EA",
     "background_source": "master", "split_slides": 1, "notes_present": true}
  ],
  "checks": {"all_layouts_from_template": true,
             "contrast_failures": [], "overflow_after_high": [],
             "placeholder_fallbacks": [], "split_slides": 0,
             "slides_built": 6, "template_layout_count": 11},
  "brand": {"major_font": "...", "minor_font": "...", "theme_colors": {...}}
}
```

## `content_model.json`

The exact content used: `slides[]` with `n`, `role`, `message`, `subtitle`,
`bullets[]` (`text`, `quote`, `page`), `notes`, `anchor`.

## `deck_report.md`

Template size/layouts, theme fonts/colours, slide mapping table, contrast/overflow
results, placeholder fallbacks, limits.

## Preview

Exactly one of a real `preview.pdf`/`preview.png` or
`preview_not_rendered.json` with `rendered: false`, `reason`, `checked_paths`.

## `result.json` counts

`template_layouts`, `template_slides`, `content_slides`, `slides`,
`contrast_failures`, `overflow_high`, `placeholder_fallbacks`, `split_slides`,
`preview_rendered`.

## Status semantics

- `ok`: deck written, all slides use template layouts, content model present.
- `partial`: no template, no content, a layout outside the template, or zero
  slides.
- `empty`: no content.
- `error`: unreadable case/template.

## Brand rules

- Only the theme major/minor fonts are explicitly assigned.
- Only theme colours are used for text/source; no ad-hoc palette.
- A contrast failure is disclosed; it is not silently “fixed” with a non-brand
  colour.
