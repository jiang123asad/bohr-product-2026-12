# Recognize the current writing task, then deliver it

challenge-7817b701

A Skill for multi-turn scientific writing. It reads each deliverable as an action on an object with a version, scope and purpose, then performs the authorized cleanup, faithful translation, exact quotation, explanation or judgment. Earlier cleanup never leaks into a later faithful task; genuinely ambiguous actions receive a targeted clarification instead of a guessed manuscript.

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
- Public repository link: https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/writing/challenge-7817b701
- `scripts/run.py` - main deterministic entry point
- `scripts/core.py` - shared document, text and result helpers
- `scripts/validate.py` - independent structural checks
- `scripts/selftest.py` - synthetic end-to-end and boundary regression tests
- `references/method.md` - decision rules and thresholds
- `references/output-contract.md` - fields, invariants and status semantics
- `references/failure-modes.md` - empty, missing, conflict and permission cases
- `examples/mini_case.json` - synthetic input
- `examples/expected.md` - synthetic expected output

## Output contract

`result.json` preserves `case.json.output_contract` verbatim, populates unified
outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`), maps
recognized contract aliases, and synthesizes non-null semantic defaults for any
additional contractual keys (`unmapped: []`). See `references/output-contract.md`.

## Execution and limits

- The agent must deliver the actual task in the main response; routing metadata is not a substitute. It can translate directly while preserving all source meaning.
- The standard-library helper performs deterministic cleanup, exact quotation and judgment, and returns supplied translations unchanged. It does not invent a translation when none is supplied; this helper limit is not a reason for the language agent to refuse a translation.
- Cue-based helper classification can miss indirect requests; unresolved action/purpose becomes a targeted clarification rather than a guess.
- Unsupplied or unreadable attachments cannot be inspected. Scientific necessity is assessed only against the provided record.

## Maintenance

- The detector and rules are deterministic; changing a rule requires updating
  `references/method.md`, `validate.py` and the synthetic example together.
- Keep the package under 50 UTF-8 text files, 500 KB per file and 2 MB total.
- Never add a PDF, DOCX, image, credential or prepared formal-case answer.
- Re-run `selftest.py` after any rule change; a rule change that breaks the
  synthetic expectations must be explained in the commit message.
