# Expected output for the synthetic equation example

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

`mini_formulas.xml` contains one MathML formula, `F = m·a`, with the definition
sentence "where F is force in N, m is mass in kg, and a is acceleration in
m/s^2." `mini_case.json` supplies three checks.

Actual local output:

| Field | Value |
|---|---|
| `status` | `ok` |
| `equations` | 1 (`eq-F`, label `(1)`) |
| `latex` | `F = m \cdot a` |
| `origin` | `mathml` |
| `symbols` | 3: `F` (N), `m` (kg), `a` (m/s^2) |
| symbol origin | all `explicit`, with definition quote and locator |
| checks | 3 requested, 3 executed |
| `dim-F` | `pass` (N = kg·m·s⁻²) |
| `num-F` | `pass` (2 × 5 = 10) |
| `lim-sinc` | `pass` (lim sin(x)/x = 1) |
| `proof_claimed` | `false` |
| `validate.py` | exit 0, `ok: true`, 0 errors |

Why `ok`: a structure-preserving MathML formula was extracted, all three symbols
were grounded in a quoted definition, all supplied checks passed under the given
units/values, and no proof was claimed.

The output is not a claim that `F = ma` is proven; it is a consistency test.
A deliberately wrong expected value (11 instead of 10) produces
`bad-num: fail` and `status: partial`, which the self-test verifies.

Run:

```bash
python scripts/run.py --input examples/mini_case.json --out /tmp/mini_eq --work /tmp/mini_eq_work
python scripts/validate.py --input examples/mini_case.json --result /tmp/mini_eq/result.json
```

Expected console: `OK -> ... (1 equations, 3/3 checks pass)`.
