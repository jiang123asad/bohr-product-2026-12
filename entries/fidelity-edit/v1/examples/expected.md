> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini_case.json` (six invented targets E01-E06).

Expected `result.json` and artifacts:

- `status: partial` because E03 (empty triad) is flagged for author review.
- `feature_ledger` has 13 rows: 5 formulaic transitions, 3 inflated claims,
  1 empty triad, 1 not-X-but-Y, 1 double hedge, 2 em dashes. 7 spans are
  rewritten, 5 deleted, 1 flagged, 0 kept.
- `fidelity_checklist` has 6 rows: 5 `ok`, 1 `flagged` (E03). E04 negation
  drop and E05 hedge drop are recorded as `expected` (explained by the ledger);
  no target has `needs_review` or `error`.
- `replacements` has 6 rows with original, revised and reasons; E03 is
  unchanged and also appears in `unchanged_targets`.
- `sentence_changes` has 6 rows (one revised sentence per changed target, E03
  kept).
- `stats.global`: 13 features before, 1 after (the flagged triad), similarity
  0.601; `stats.targets` has 6 rows.
- `scope_check.locked_scope_ok` is true; the unnumbered context paragraph in
  the manuscript is not among the targets and is not changed.
- `contract_selfcheck.ok` is true: `case_id`, `manuscript`, `feature_ledger`,
  `diff`, `status`, `uncertainty`, `language` are all non-null.
- `fidelity_report.json` has `ok: true`: no number or citation changed
  (3 numbers before and after).

Expected artifacts under `/app/output`: `edited_manuscript.md`,
`before_manuscript.md`, `replacements.md`, `fidelity_checklist.md`,
`fidelity_checklist.csv`, `sentence_changes.md`, `feature_ledger.csv`,
`feature_ledger.json`, `ai_feature_checklist.json`, `stats.json`,
`edit_diff.patch`, `fidelity_report.json`, `result.json`.

`python scripts/selftest.py` must print `SELF-TEST PASS`, and
`python scripts/validate.py --input examples/mini_case.json --result
/app/output/result.json` must report `"ok": true` with no errors or warnings.
This is a synthetic example, not a formal case answer.
