# Expected output for the synthetic comparison example

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

`mini_workorder.json` has two documents:

- D1: adsorption of methylene blue on activated carbon; removal efficiency
  increased 60% -> 85%, `p = 0.02`.
- D2: same task/material/pollutant/metric/units; removal efficiency decreased
  85% -> 60%, `p = 0.03`.

Both documents are comparable on the core dimensions. Their directions conflict.
This is a synthetic test of the comparison machinery, not a scientific finding.

Actual local output:

| Field | Value |
|---|---|
| `status` | `ok` |
| `documents` | 2 |
| `fields` | 13 (6 requested + 7 defaults) |
| matrix cells | 26 |
| reported cells | 20 |
| `comparability.pairs` | 1 |
| D1/D2 comparable | `true` |
| `comparability.pooling` | `not_attempted` |
| `agreements` | `[{"metric": "removal efficiency", "state": "conflict"}]` |
| `conflicts` | 1 |
| `synthesis_inferences` | 2 (conflict attribution + comparable-group caution) |
| `source_findings` | 20 (only quoted cells) |
| `validate.py` | exit 0, `ok: true`, 0 errors |

The two inferences are tagged `inference: true` with `based_on` D1/D2. The
conflict is retained; no average and no pooled effect are produced. `coverage`
states that only supplied documents are covered.

Why `ok`: at least two documents, a complete matrix structure, locators for
every reported cell, one comparable pair, and a conflict honestly retained.
`ok` does not mean the papers agree.

Run:

```bash
python scripts/run.py --input examples/mini_workorder.json --out /tmp/mini_syn --work /tmp/mini_syn_work
python scripts/validate.py --input examples/mini_workorder.json --result /tmp/mini_syn/result.json
```

Expected console: `OK -> ... (2 docs, 1 conflicts)` and validator JSON with
`"ok": true`.
