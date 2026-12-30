> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic provenance expected output

Input: `examples/provenance_case/` (`input.json`, `task.md`, `sources.json`,
`evidence.json`, `source-cards/S01.md`, `source-cards/S02.md`; invented data).

Run:

```bash
python scripts/run.py --input examples/provenance_case \
  --task examples/provenance_case/task.md --out /tmp/term-bank-demo
python scripts/validate.py --input examples/provenance_case \
  --result /tmp/term-bank-demo/result.json \
  --report /tmp/term-bank-demo/validation.json
```

Expected:

- `status: partial`
- `stats.input_rows: 6`, `stats.terms: 4`, `stats.duplicates_merged: 2`,
  `stats.pending: 1`, `stats.evidence_missing: 0`,
  `stats.abbreviation_terms: 2`, `stats.source_records: 2`
- `literature_sources` has `S01` and `S02` once each, both with `status: ok`
  and a linked card file. `sources.json` and the two cards do not produce three
  literature sources.
- `hydraulic retention time` links `HRT`; `transmembrane pressure` links `TMP`;
  both abbreviations appear in `aliases`, in `changes.json` as
  `link_abbreviation`, and are attested on a source card.
- `alginate` has an empty target, `status: pending`, and retains its verified
  source-card quote with `evidence_level: B`.
- All four terms have `quote_status: verified_source`.
- `validate.py` reports `"ok": true`.

`python scripts/selftest.py` also executes this fixture. This is a synthetic
example, not a formal case answer.
