> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini_case.json` (six invented targets E01-E06).

Expected `result.json`:

- `status: partial` because one target is flagged for author review.
- `feature_ledger` has 13 rows; each row has a span, feature family,
  action, before/after text, rationale and meaning risk.
- Formulaic transitions and empty spans are deleted; inflated claims and the double hedge are
  rewritten; the em-dash aside is rewritten.
- The flagged target has no automatic rewrite and remains in the manuscript.
- `fidelity_report.ok` is true: no number or citation changed.

Expected artifacts: `edited_manuscript.md`, `before_manuscript.md`,
`feature_ledger.csv`, `feature_ledger.json`, `edit_diff.patch`,
`fidelity_report.json`.

`python scripts/selftest.py` must print `SELF-TEST PASS`. This is a synthetic
example, not a formal case answer.
