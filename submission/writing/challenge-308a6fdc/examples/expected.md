> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini_case.json` (seven invented ultrafiltration materials) and
`examples/none.md`.

Expected `result.json`:

- `status: ok`
- `manuscript` contains the six section headings and the supplied 38%, 82%, 10 mg/L and 30 min values.
- `claim_ledger` has one row per factual draft sentence; each row has a material id, a verbatim quote and a locator.
- `missing` is empty; `uncertainty` explains that the draft is composed from supplied sentences.
- `output_contract` is copied verbatim from the case.

Expected artifacts: `manuscript.md`, `claim_ledger.csv`, `claim_ledger.json`,
`evidence_map.md`, `material_index.csv`.

`python scripts/selftest.py` must print `SELF-TEST PASS`. This is a synthetic
example, not a formal case answer.
