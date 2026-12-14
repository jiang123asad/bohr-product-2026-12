# Remove redundant defensive language, keep necessary limits

challenge-44dab433

A Skill for the revision pass on a finished discussion. It treats every defensive span as a decision: keep it because it carries a real boundary, remove it because it carries no evidence, or rewrite it because the claim is broader than the data.

## Requirements

- Python 3.10 or newer.
- Standard library only. No network access, credentials or external services.
- CSV is read and written as UTF-8 with a header row.

## Install and run

```bash
python scripts/demo.py          # bundled synthetic manuscript, one command
```

For a real case, copy this directory to `/skills/weekly-skill` (the evaluator's
mount point), or run it in place:

```bash
python scripts/run.py --input /input/case.json --task /input/task.md \
  --out /app/output --work /app/work
python scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
python scripts/selftest.py
python scripts/regression.py   # 278 positive/negative boundary checks
```

The 3-minute roadshow script is in `ROADSHOW.md`.

If `/input/task.md` is absent, pass `--task examples/none.md` or omit `--task`.
The scripts also accept local paths for development. `run.py` additionally
accepts `--edits /path/revised.md`; unsafe, no-op, incomplete or out-of-target
candidates are rejected with an explicit `partial` result, and the complete
deterministic revision is retained. Accepted candidates receive a final
source-offset audit so counts and rationale describe the actual response.

## Files

- `SKILL.md` - entry point and frontmatter
- `SUBMISSION.md` - task, design and honest effect statement
- Public repository link: https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/writing/challenge-44dab433
- `scripts/run.py` - main deterministic entry point
- `scripts/demo.py` - one-command synthetic demo
- `ROADSHOW.md` - 3-minute product demo, judge questions and limits
- `scripts/core.py` - shared document, text and result helpers
- `scripts/defensive.py` - shared defensive-language taxonomy and editor
- `scripts/validate.py` - independent structural checks
- `scripts/selftest.py` - synthetic end-to-end test
- `scripts/regression.py` - 94 positive and 184 negative finalist boundary checks
- `references/method.md` - decision rules and thresholds
- `references/output-contract.md` - fields, invariants and status semantics
- `references/failure-modes.md` - empty, missing, conflict and permission cases
- `examples/mini_case.json` - synthetic input
- `examples/expected.md` - synthetic expected output

## Output contract

`result.json` preserves `case.json.output_contract` verbatim, fills recognized
keys, sets unknown keys to `null` and lists them in
`contract_compliance.unmapped`. Its default `text` field is the complete revised
manuscript; `uncertainty` and `uncertainties` are identical arrays. `manuscript`,
`revised_manuscript` and `main_result` must equal `text`. Evidence rows carry
material ids and verbatim quotes whenever a lexical material match exists.
Rationale rows carry absolute source offsets and separate proposed/final actions.
See `references/output-contract.md`.

## Finalist hardening

Version 1.2.0 preserves the complete-response and Agent-audit contract while adding
clause-level cleanup for mixed finding/boilerplate sentences, canonical Chinese
rules, per-record evidence matching, bidirectional duplicate-limitation checks,
multi-target scopes and structural locks. `scripts/regression.py` verifies 94
authorized-edit cases and 184 scientific/scope/fidelity negative cases.

## Limits

- Does not verify whether a limitation is scientifically complete; it checks whether the manuscript's claim is supported by the supplied records.
- Lexical detection can miss implicit hedging and field-specific cautious phrasing.
- Does not rewrite the scientific argument or add new limitations.
- A blocked edit leaves a redundant span in place; this is intentional when removing it would lose a number or citation.

## Maintenance

- The detector and rules are deterministic; changing a rule requires updating
  `references/method.md`, `validate.py` and the synthetic example together.
- Keep the package under 50 UTF-8 text files, 500 KB per file and 2 MB total.
- Never add a PDF, DOCX, image, credential or prepared formal-case answer.
- Re-run `selftest.py` after any rule change; a rule change that breaks the
  synthetic expectations must be explained in the commit message.
