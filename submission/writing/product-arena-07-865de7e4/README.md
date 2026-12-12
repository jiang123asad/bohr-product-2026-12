# LaTeX authoring, repair and honest compilation

product-arena-07-865de7e4

A Skill for LaTeX projects that separates structural repair from content rewriting. It changes only defects it can name, records every change in a diff, and never claims a PDF exists when no engine ran.

## Requirements

- Python 3.10 or newer.
- Standard library only. `pypdf` is optional for text-based PDFs; docx is read
  with `zipfile` and XML, so `python-docx` is not required.
- No network access, credentials or external services.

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
- Public repository link: https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/writing/product-arena-07-865de7e4
- `scripts/run.py` - main deterministic entry point
- `scripts/core.py` - shared document, text and result helpers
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

- Cannot guarantee visual layout, font availability or page count without a local engine.
- Does not install TeX Live or download packages.
- Does not rewrite scientific content or resolve missing references.
- The development environment has no TeX engine; the self-test verifies the honest no-engine path.

## Maintenance

- The detector and rules are deterministic; changing a rule requires updating
  `references/method.md`, `validate.py` and the synthetic example together.
- Keep the package under 50 UTF-8 text files, 500 KB per file and 2 MB total.
- Never add a PDF, DOCX, image, credential or prepared formal-case answer.
- Re-run `selftest.py` after any rule change; a rule change that breaks the
  synthetic expectations must be explained in the commit message.
