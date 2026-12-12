# Output contract — paper to academic deck

`result.json` always contains `case_id`, `challenge_id`, `status`,
`output_contract` (verbatim), `summary`, `artifacts`, `evidence`, `uncertainty`,
`missing`, `sources`, `change_records`, `validation`. Recognized contract keys
are aliased at the top level.

## `deck.pptx`

- editable text (no text-as-image);
- slide count = `outline.slides` length;
- speaker notes non-empty on every slide;
- footer `Source: p. N` on every content slide;
- page number;
- 16:9 by default, or the template's size.

## `outline.json`

```json
{
  "paper_title": "...",
  "source": "paper.pdf",
  "target_slide_count": 8,
  "actual_slide_count": 8,
  "slides": [
    {
      "n": 1, "role": "title", "message": "...", "anchor": {"page": 1},
      "bullets": [{"text": "...", "quote": "...", "page": 1,
                    "quote_verified": true, "numeric_check": "pass"}],
      "notes": "...", "anchor_valid": true, "message_numbers_valid": true
    }
  ],
  "verification": {"rejected_bullets": [], "numeric_policy": "..."}
}
```

## `evidence_map.json`

One entry per slide:

```json
{
  "slide": 4,
  "role": "result",
  "message": "Compound X increased grain yield by 23% (p = 0.004, n = 48).",
  "anchor": {"page": 3, "figure": "Figure 1"},
  "quotes": [{"text": "...", "page": 3, "quote_verified": true,
              "numeric_check": "pass"}],
  "message_numbers_valid": true,
  "notes_present": true
}
```

## `speaker_notes.md`

`# Speaker notes`, paper title, then per slide: message, notes, evidence pages.

## `deck_report.md`

Slide map table, verification policy, rendering status, limitations.

## `extracted_figures.json`

`label -> {page, caption, path, width, height}`. Omitted when no figure image was
extracted.

## `preview.pdf` / `preview.png` / `preview_not_rendered.json`

Exactly one of:
- a real preview produced by a renderer;
- `preview_not_rendered.json` with `rendered: false`, `reason`, `checked_paths`.

## `result.json` counts

`pages`, `extracted_chars`, `captions`, `figures_extracted`, `slides`, `bullets`,
`rejected_bullets`, `preview_rendered`.

## Status semantics

- `ok`: deck written, at least 3 slides, verification run, notes present.
- `partial`: no text layer, fewer than 3 slides, deck writing failed, or template
  unreadable.
- `empty`: no paper.
- `error`: unreadable case.

## Verification fields

`quote_verified` is `true` only when the normalized quote is a substring of the
anchor page. `numeric_check` is `pass` only when every numeric token in the
bullet/message occurs on that page. `rejected_bullets` is never silently empty:
if bullets were withheld, the count and the uncertainty statement are present.
