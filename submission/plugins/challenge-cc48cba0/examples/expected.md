# Expected output for the synthetic Bib Hygiene fixture

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

Input: `examples/mini_case.json` + `examples/workspace/library.bib` +
`examples/workspace/manuscript.tex`. All records, names, DOIs and the credential
string are invented for testing. The DOI-like values are not real records.

## Expected status and counts

| Field | Expected |
|---|---|
| `status` | `partial` (an unresolved citation and an invalid DOI need a human) |
| `metrics.entries_in` | 7 |
| `metrics.entries_out` | 6 |
| `metrics.duplicate_groups` | 1 |
| `metrics.entries_merged` | 1 |
| `metrics.keys_changed` | 2 |
| `metrics.unresolved_citations` | 1 |

## Expected duplicate merge

`Smith2021` is merged into `smith2021green`. The canonical entry is the one with
the DOI. The competing `journal` values are listed in
`duplicates[0].field_conflicts`; the canonical `Nature Cities` value is kept.

## Expected key changes

| Old | New | Reason |
|---|---|---|
| `Smith2021` | `smith2021green` | duplicate member merged into canonical |
| `2020wang` | `wang2020aira` | unsafe key (starts with a digit); generated key collided with `wang2020air` and got an `a` suffix |

`key_map.json` must contain exactly these two mappings.

## Expected citation result

- `\citep{smith2021green, wang2020air}` is unchanged.
- `\citet{Smith2021}` becomes `\citet{smith2021green}`.
- `\cite{2020wang}` becomes `\cite{wang2020aira}`.
- `\cite{missing2024}` stays unresolved and is listed in
  `citations.unresolved`.
- `\cite{commentedOutKey}` inside a `%` comment is ignored.

## Expected privacy result

- `file` and `annote` are removed from `library.clean.bib`.
- The synthetic credential canary is redacted and the containing field is
  dropped; neither it nor `PRIVATE_NOTE_CANARY_7f3a` appears anywhere in the
  output.
- `permissions.used` is `["files.read"]` in dry-run.
- `input_integrity.unchanged` is `true`.

## Expected artifacts

```
artifacts/library.clean.bib
artifacts/manuscript.patched.tex
artifacts/key_map.json
artifacts/hygiene_report.md
artifacts/hygiene_report.json
```

`validate.py` should exit 0 with `ok: true` and no errors. The actual status is
`partial` because the plugin reports real review items; `validation.ok` is about
structural integrity, not about whether the bibliography is publication-ready.

## Commands

```bash
python scripts/run.py \
  --input examples/mini_case.json \
  --task examples/none.md \
  --out /tmp/bibhygiene-mini \
  --dry-run
python scripts/validate.py \
  --input examples/mini_case.json \
  --result /tmp/bibhygiene-mini/result.json
```
