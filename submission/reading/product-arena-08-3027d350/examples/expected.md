# Expected output for `mini_case.json`

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

The input is a short text extraction, not a PDF, so this example exercises the
structure pass, not the page-geometry pass. Actual output from version 1.0.0:

| Field | Expected value |
|---|---|
| `status` | `partial` |
| `counts.documents` | 1 |
| `counts.pages` | 1 (virtual page) |
| `counts.sections` | 5 |
| `counts.paragraphs` | 13 |
| `counts.captions` | 2 |
| `counts.references` | 2 |
| `counts.tables` | 0 |
| `counts.equations` | 0 |
| `parse_confidence.score` | 0.4 (capped, no page geometry) |
| `contract_compliance.unmapped` | `[]` for the four known contract keys |

Sections found: `Abstract`, `1 Introduction`, `2 Methods`, `3 Results`,
`References`. Captions: `Figure 1` and `Table 1`; both keep
`caption_of: null` because a text extraction has no figure/table regions.

Uncertainty includes:

- `No PDF file found; parsed provided text extraction ... without page geometry.`
- `provided_text_no_original_page_geometry` in the document confidence issues.

Missing: original page geometry and bbox anchors. The table-like lines are
retained as paragraphs, not converted into a fake table, because a text stream
without x-coordinates cannot establish cell membership.

Why `partial` and not `ok`: the source has no page width/height or bbox, so the
parser cannot verify reading order, table cells or figure association. Claiming
`ok` would overstate what was verified.

Run:

```bash
python scripts/run.py --input examples/mini_case.json --out /tmp/mini_pdf_out --work /tmp/mini_pdf_work
python scripts/validate.py --input examples/mini_case.json --result /tmp/mini_pdf_out/result.json
```

`validate.py` exits 0 with one warning: three front-matter paragraphs are
outside any section (title, authors, and the label line).
