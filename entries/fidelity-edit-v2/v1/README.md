# Faithful editing of AI-like academic prose

ai-e194e609

A Skill for rewriting only the passages the editor marked. It treats a feature hit as a candidate, not a verdict; every change has a span, a rule, a rationale and a meaning-risk flag.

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

## Targets, settings and overrides

- Target discovery: explicit `targets`/`candidates` -> Word paragraphs whose
  text starts with `E01 ...` (the label prefix is preserved; the rest of the
  paragraph is the replaceable target) -> paragraphs with yellow-highlighted
  runs (whole paragraph is the target, highlights locate the expressions) ->
  paragraphs with a detected feature. Unnumbered paragraphs are read-only.
- Optional `config`/`settings` keys: `language`, `genre`, `tone`, `scope`,
  `locked_targets` (kept verbatim), `author_requirements`; recorded in
  `result.json.config_used`, checked by `result.json.scope_check`.
- Optional agent override file `/app/work/edits.json` (or `--edits`):
  `{"targets": {"E01": "full replacement paragraph"}, "features": {"F0004":
  {"action": "keep|rewrite|delete", "after": "...", "note": "..."}}}`.
  Re-run `run.py` to rebuild every output with the overrides applied.

## Files

- `SKILL.md` - entry point and frontmatter
- `SUBMISSION.md` - task, design and honest effect statement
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

- Rules are lexical and span-level; irony, field-specific rhetoric and long-range argument structure are outside their reach.
- Not a plagiarism checker, citation verifier or translator.
- Cannot guarantee that a rewrite is semantically identical; uncertain cases are flagged, not silently changed.
- Does not edit legal/medical safety text or reviewer-response letters.

## Maintenance

- The detector and rules are deterministic; changing a rule requires updating
  `references/method.md`, `validate.py` and the synthetic example together.
- Keep the package under 50 UTF-8 text files, 500 KB per file and 2 MB total.
- Never add a PDF, DOCX, image, credential or prepared formal-case answer.
- Re-run `selftest.py` after any rule change; a rule change that breaks the
  synthetic expectations must be explained in the commit message.
