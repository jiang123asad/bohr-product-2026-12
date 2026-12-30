> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini_case.json` and `examples/glossary.md` (invented terms).

Expected `result.json`:

- `status: partial`
- `stats.input_rows: 13`, `stats.terms: 9`, `stats.duplicates_merged: 4`,
  `stats.conflict_groups: 1`, `stats.pending: 2`,
  `stats.no_attested_target: 1`, `stats.definition_missing: 1`
- `membrane fouling` has two conflict rows, 膜污染 and 膜结垢, both with
  `status: conflict`.
- `alginate` has an empty target, `status: pending`, and a pending entry with
  reason `no_attested_target`.
- `concentration polarization` is present with `definition_status: missing`.
- Every term carries `evidence_level`, `quote_status`, `review_status`,
  `evidence_ids` and `source_locator`. Some terms are expected to have
  `evidence_level: D` because this small fixture has no source card for them.

Expected artifacts: `terms.csv`, `terms.json`, `pending.json`, `sources.json`,
`evidence.json`, `changes.json`, `run-log.json`, `summary.md`.

`python scripts/selftest.py` must print `SELF-TEST PASS`. This is a synthetic
example, not a formal case answer.
