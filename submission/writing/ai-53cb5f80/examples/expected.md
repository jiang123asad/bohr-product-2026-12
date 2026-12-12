> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini_case.json` (twelve invented candidates C01-C12).

Expected `result.json`:

- `status: ok`
- `counts`: 12 candidates, 12 decisions, 7 must_fix, 1 optional, 4 preserve.
- Each decision has a candidate id, observed features, primary function,
  decision, binary verdict, reason code, locator and handling direction.
- C04, C08, C09 and C11 are preserve; C10 is optional; the rest are must_fix.
- No `edited_manuscript.md` or diff is produced.

Expected artifacts: `decision_table.csv`, `decision_table.md`,
`decisions.json`.

`python scripts/selftest.py` must print `SELF-TEST PASS`. This is a synthetic
example, not a formal case answer.
