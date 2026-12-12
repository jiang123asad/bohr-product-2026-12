# Method — template and layout adaptation

## 1. Template inventory

`inspect_template` opens the `.pptx` and records:

- slide width/height;
- master count;
- every layout: index, name, placeholder index/type/name/geometry;
- theme major/minor Latin fonts;
- theme colour scheme (`dk1`, `lt1`, `dk2`, `lt2`, `accent1..6`, `hlink`,
  `folHlink`);
- number of existing example slides.

Theme XML is read from the master's theme relationship; no colour is guessed
from a screenshot.

## 2. Layout selection

For each content role, each layout gets a score:

| Role | Score components |
|---|---|
| title | center/title (+6), subtitle (+4), name hint (+3) |
| section | name contains `section` (+5), title (+3) |
| content | title (+5), body/object (+4), name hint (+3) |
| picture | picture (+5), title (+4), body (+2) |

A small area bonus breaks ties. The highest score wins; if no layout has a
usable body, the Skill adds a textbox inside the declared margins and records
`placeholder_fallback`.

## 3. Typography

- title: theme major font;
- body/source/notes: theme minor font;
- title 28–30 pt, body 18 pt base;
- body may shrink by 1 pt steps to a **13 pt floor**; below that, split.

The explicit font names are written to every run so the deck does not silently
fall back to a viewer default. The theme font names are recorded; if they are
not installed on the rendering machine, substitution is a viewer issue and is
reported.

## 4. Overflow

For a text box of width `w` and height `h` at font size `s`:

```
chars_per_line ≈ w * 72 / (0.5 * s)
lines ≈ ceil(len(text) / chars_per_line)
height ≈ lines * 1.2 * s / 72 + paragraph spacing
```

`deckcore.estimate_overflow` returns `low`, `medium` or `high`.

Policy:

1. try the base size;
2. reduce by 1 pt until it fits or 13 pt;
3. if still high, split bullets into chunks that fit at 13 pt and create
   continuation slides with the same layout and title `(cont.)`;
4. record `overflow_before`, `overflow_after`, `font_size`, `split_slides`.

No text is shrunk below 13 pt.

## 5. Contrast

Resolve the background in order:

1. `slide.background.fill` (solid);
2. `layout.background.fill`;
3. `master.background.fill`;
4. theme `lt1` (assumed).

Resolve text colour: theme `dk1` by default; choose among `dk1`, black and white
the one with the highest WCAG contrast against the background.

WCAG relative luminance:

```
L = 0.2126 R + 0.7152 G + 0.0722 B   (linearized sRGB)
ratio = (L_light + 0.05) / (L_dark + 0.05)
```

Thresholds: body 4.5:1, large title 3:1. A failure is recorded, not silently
fixed by inventing a new brand colour.

## 6. Placeholder cleanup

- fill title/subtitle/body;
- fill slide number if present;
- leave date/footer;
- remove other empty placeholders so the deck does not show “Click to add text”.

## 7. Source anchor

A small `Source: p. N · Figure X` line is added in the theme minor font and a
dark theme colour, inside the bottom margin. It is structural metadata, not a
scientific claim.

## 8. Audit

`layout_report.json` records per slide:

- layout name;
- placeholder fallbacks;
- font size;
- overflow before/after;
- contrast ratio and background source;
- split count;
- notes presence.

`checks` aggregates: all layouts from template, contrast failures, overflow
after fitting, placeholder fallbacks, split slides, template layout count.

## 9. Determinism

No random selection. Layout scores are deterministic; ties break by layout
index. The same template + content produces the same mapping and text.
