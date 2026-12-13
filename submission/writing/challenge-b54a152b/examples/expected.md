> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini_case.json` (seven invented records, four outline items)
and `examples/none.md`.

Expected `result.json`:

- `status: ok`
- `coverage.records: 7`, `coverage.records_used: 5`, `coverage.suppressed: 3`
- `suppressed`: M06 and O03 as unverified, M07 as a removed unsourced caveat.
- `claim_map` has five rows; `evidence` and `evidence_log` each have five rows with direct quotes and locators.
- `language: en` is filled from the explicit contract, which remains verbatim.
- Checklist D1-D8 all pass; draft word count is 72 within 70-260.

Expected clean draft sections: Principal findings, Interpretation, Limitations,
Future directions. The draft contains 38%, 82%, 10 mg/L and the single-feed
limitation, and does not contain "Several unmeasured factors" or "remains to be
verified".

Expected artifacts: `discussion.md`, `discussion_annotated.md`,
`claim_map.json`, `lint_report.csv`, `checklist.md`, `checklist.json`.

`python -B scripts/selftest.py` must print `SELF-TEST PASS`. This is a synthetic
example, not a formal case answer.
