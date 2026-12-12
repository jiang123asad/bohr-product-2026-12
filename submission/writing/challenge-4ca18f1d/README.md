# Build an attested Chinese-English terminology database

challenge-4ca18f1d

A Skill for accumulating terminology without guessing. Every target term must be attested in the supplied material; a source term with no target becomes a pending item, and a source term with two attested targets becomes a flagged conflict rather than a silent choice.

## Requirements

- Python 3.10 or newer.
- Standard library only. No network access, credentials or external services.
- CSV is read and written as UTF-8 with a header row.

## Install and run

Copy this directory to `/skills/weekly-skill` (the evaluator's mount point), or
run it in place:

```bash
python scripts/run.py --input /input/case.json --task /input/task.md \
  --out /app/output --work /app/work
python scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
python scripts/selftest.py
```

If `/input/task.md` is absent, pass `--task examples/none.md` or omit `--task`.
The scripts also accept local paths for development.

## Files

- `SKILL.md` - entry point and frontmatter
- `SUBMISSION.md` - task, design and honest effect statement
- Public repository link: https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/writing/challenge-4ca18f1d
- `scripts/run.py` - main deterministic entry point
- `scripts/core.py` - shared document, text and result helpers; CSV/JSON writers
- `scripts/validate.py` - independent structural checks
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
`contract_compliance.unmapped`. See `references/output-contract.md`.

## Limits

- Does not search the web, read paywalled papers or verify a term against an external standard.
- Does not machine-translate or infer a target from context.
- Cannot resolve a genuine terminological conflict; it presents the candidates for an author or domain expert.
- Inline extraction is conservative and may miss pairs written in free prose without a delimiter.

## Maintenance

- The detector and rules are deterministic; changing a rule requires updating
  `references/method.md`, `validate.py` and the synthetic example together.
- Keep the package under 50 UTF-8 text files, 500 KB per file and 2 MB total.
- Never add a PDF, DOCX, image, credential or prepared formal-case answer.
- Re-run `selftest.py` after any rule change; a rule change that breaks the
  synthetic expectations must be explained in the commit message.
