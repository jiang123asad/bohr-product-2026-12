> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini_case.json` (seven invented records, four outline items)
and `examples/none.md`.

Expected `result.json`:

- `status: ok`
- `coverage.records: 7`, `coverage.records_used: 5`, `coverage.suppressed: 3`
- `suppressed`: M06 and O03 as unverified, M07 as a removed unsourced caveat.
- `claim_map` has five rows; `evidence` and `evidence_log` each have five rows with direct quotes, locators, `quote_span` and `draft_span`.
- `rewrite_audit` has seven rows: M01-M05 `unchanged` (5), M06 `suppressed_unverified` (1), M07 `suppressed_redundant` (1); `rewrite_summary.total: 7`, `meaning_check_fail: 0`.
- `unchanged_items` lists the five unchanged sentences; `rejected_items` lists M06, M07 and outline item O03.
- `contract_check` has `ok: true`, `verbatim_preserved: true`, `counts: {fields: 7, ok: 7, warn: 0, fail: 0}`; `contract_checklist.json` mirrors it.
- `language: en` is filled from the explicit contract, which remains verbatim.
- Checklist D1-D8 all pass; draft word count is 72 within 70-260.

Expected clean draft sections: Principal findings, Interpretation, Limitations,
Future directions. The draft contains 38%, 82%, 10 mg/L and the single-feed
limitation, and does not contain "Several unmeasured factors" or "remains to be
verified".

Expected artifacts: `discussion.md`, `discussion_annotated.md`,
`claim_map.json`, `lint_report.csv`, `rewrite_audit.json`, `rewrite_audit.csv`,
`checklist.md`, `checklist.json`, `contract_checklist.json`.

`python -B scripts/selftest.py` must print `SELF-TEST PASS`. The self-test also
runs synthetic mixed-clause, Chinese, contract-warning/mismatch, rejected-agent,
empty and missing-input checks. This is a synthetic example, not a formal case
answer.
