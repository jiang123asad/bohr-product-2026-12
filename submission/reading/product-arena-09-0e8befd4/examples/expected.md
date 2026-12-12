# Expected output for the synthetic nanopublication example

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

`mini_paper.txt` has five sentences; `mini_assertions.json` supplies two
assertions:

1. Activated carbon **increases** removal efficiency from 60% to 85% at pH 7;
2. the increase is **associated_with** surface area (`p = 0.02`).

Both quotes are verbatim in paragraph `p001`. Source metadata: DOI
`10.1000/synthetic.np`, title, one author, year 2024.

Actual local output:

| Field | Value |
|---|---|
| `status` | `ok` |
| assertions | 2 |
| verified | 2 |
| needs_review | 0 |
| rejected | 0 |
| paragraphs | 5 (sentence spans) |
| `nanopubs.jsonld` | 2-node `@graph` |
| SPO 1 | `Activated carbon` — `increases` — `removal efficiency` |
| SPO 2 | `increase` — `associated_with` — `surface area` |
| conditions | `pH 7` for assertion 1 |
| evidence | exact sentence + `p001` + char span |
| `validate.py` | exit 0, `ok: true`, 0 errors |

Without the agent file, heuristic mode finds at least three candidates but marks
them `needs_review` and sets `status: partial`; it does not pretend the
subject/object boundaries are verified.

A fabricated quote is rejected and listed in `quality.rejected_supplied`; an
object absent from the evidence (`TiO2`) is rejected with
`object_not_in_evidence`. The correction is not silently applied.

Run:

```bash
mkdir -p /tmp/mini_np_work
cp examples/mini_assertions.json /tmp/mini_np_work/assertions.json
python scripts/run.py --input examples/mini_case.json --out /tmp/mini_np --work /tmp/mini_np_work
python scripts/validate.py --input examples/mini_case.json --result /tmp/mini_np/result.json
```

Expected console: `OK -> ... (2 assertions, 2 verified)`.
