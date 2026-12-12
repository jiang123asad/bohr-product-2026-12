> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini_case.json` (an invented discussion with eight sentences).

Expected `result.json`:

- `status: ok`
- `counts.issues: 7`; `keep: 1`, `remove: 5`, `rewrite: 1`, `flag: 0`
- `fidelity.ok: true`; one necessary limitation retained.
- `revised.md` keeps 38%, 82%, 10 mg/L, 30 min and the single-feed
  limitation; it removes "It is important to note", "Several unmeasured
  factors", the repeated single-feed sentence, "should be interpreted with
  caution" and "Further research is needed", and changes "may potentially"
  to "may".

Expected artifacts: `revised.md`, `original.md`, `diff.patch`,
`rationale.csv`, `rationale.json`, `fidelity_report.json`.

`python scripts/selftest.py` must print `SELF-TEST PASS`. This is a synthetic
example, not a formal case answer.
