# Expected output for the synthetic translation example

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

`mini_case.json` contains two source sentences, a `References` heading and one
reference entry, with a two-term glossary (`widget` -> `部件`, `relaxation` ->
`弛豫`).

Prepare (`--stage prepare`) without translations:

| Field | Value |
|---|---|
| `status` | `partial` |
| `segments` | 4 |
| ids | `p0001`, `p0002`, `h0003`, `r0004` |
| translatable | 3 (`p0001`, `p0002`, `h0003`) |
| reference | `r0004`, `translatable: false`, preserved |
| `coverage` | 0 |
| `untranslated` | all 3 translatable segments |
| `glossary` | 2 confirmed terms |

After finalize with `mini_translations.json`:

| Field | Value |
|---|---|
| `status` | `ok` |
| `coverage` | 1.0 |
| `qa_summary.critical` | 0 |
| `qa_violations` | [] |
| `bilingual.md` | contains `p0002` source and target with `25 °C`, `5 mg/L`, `12`, `p = 0.03`, `[3]` |
| `glossary.csv` | 2 rows, `widget -> 部件`, `relaxation -> 弛豫` |
| `validate.py` | exit 0; warnings only for missing bbox on text-only input |

The reference segment is not translated; its target is `null` and its status is
`preserved_source`.

Why this is `ok`: every translatable segment has a target, numbers/units/
citations/equation are preserved, the glossary is used consistently, the
source hedge `may` is rendered as `可能`, and the reference is preserved.

Run:

```bash
python scripts/run.py --input examples/mini_case.json --out /tmp/mini_tr --work /tmp/mini_tr_work --stage prepare
python scripts/run.py --input examples/mini_case.json --out /tmp/mini_tr --work /tmp/mini_tr_work \
  --stage finalize --translations examples/mini_translations.json
python scripts/validate.py --input examples/mini_case.json --result /tmp/mini_tr/result.json
```

`examples/mini_translations.json` is also synthetic and exists only to exercise
the merge/QA path.
