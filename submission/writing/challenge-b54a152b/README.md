# Discussion drafting without redundant defensiveness

challenge-b54a152b

A Skill for writing the discussion from the evidence outward. It decides what kind of statement each record supports before composing prose, so an unresolved question never becomes a study defect and a vague caveat never dilutes a reported finding.

## Requirements

- Python 3.10 or newer.
- Standard library only. No network access, credentials or external services.
- CSV is read and written as UTF-8 with a header row.

## Install and run

Copy this directory to `/skills/weekly-skill` (the evaluator's mount point), or
run it in place:

```bash
python -B scripts/run.py --input /input/case.json --task /input/task.md \
  --out /app/output --work /app/work
python -B scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
python -B scripts/selftest.py
```

If `/input/task.md` is absent, pass `--task examples/none.md` or omit `--task`.
The scripts also accept local paths for development.

## Files

- `SKILL.md` - entry point and frontmatter
- `SUBMISSION.md` - task, design and honest effect statement
- Public repository link: https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/writing/challenge-b54a152b
- `scripts/run.py` - main deterministic entry point
- `scripts/core.py` - shared document, text and result helpers
- `scripts/defensive.py` - shared defensive-language taxonomy and editor
- `scripts/validate.py` - independent structural checks
- `scripts/selftest.py` - synthetic end-to-end test
- `references/method.md` - decision rules and thresholds
- `references/output-contract.md` - fields, invariants and status semantics
- `references/failure-modes.md` - empty, missing, conflict and permission cases
- `examples/mini_case.json` - synthetic input
- `examples/expected.md` - synthetic expected output

## Output contract

`result.json` preserves `case.json.output_contract` verbatim, fills recognized
keys, sets unknown keys to `null` and lists them in
`contract_compliance.unmapped`. Every non-empty claim has a direct `evidence`
quote and locator; `validate.py` resolves these against the re-read input.
Explicit `language: zh` localizes the fixed discussion headings. Optional agent
edits pass through an atomic pre-entry gate: rejected prose never replaces the
safe baseline, and `edit_gate` plus `blocked_before_entry` rows explain the
`partial` status. See `references/output-contract.md`.

## Regression coverage

`python -B scripts/selftest.py` covers the English demo, accepted and rejected
agent passes, clause-level caveat prevention, numeric/citation preservation,
Chinese rule parity and necessary-caution/named-gap exceptions, localized
headings, direct evidence mapping, and empty/error validation. The test sets
`PYTHONDONTWRITEBYTECODE=1` for child processes; the package must not retain
`__pycache__` or `.pyc` files.

## Limits

- Does not invent transitions, interpretations or limitations that the records do not contain.
- The prose can be stitched from record sentences and may need author smoothing; the Skill prioritizes traceability over fluency.
- Does not search the literature or verify whether a stated limitation is complete.
- The linter is lexical; subtle hedges that use field-specific phrasing may be missed and are left in place.

## Maintenance

- The detector and rules are deterministic; changing a rule requires updating
  `references/method.md`, `validate.py` and the synthetic example together.
- Keep the package under 50 UTF-8 text files, 500 KB per file and 2 MB total.
- Never add a PDF, DOCX, image, credential or prepared formal-case answer.
- Re-run `selftest.py` after any rule change; a rule change that breaks the
  synthetic expectations must be explained in the commit message.
