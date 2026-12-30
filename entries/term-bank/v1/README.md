# Build an attested Chinese-English terminology database

challenge-4ca18f1d

A Skill for accumulating terminology without guessing. Every target term,
abbreviation link and verified quote must be attested in the supplied material.
A source term with no target becomes pending; a source term with two attested
targets becomes a flagged conflict; a term whose quote cannot be found keeps an
explicit evidence gap.

## Requirements

- Python 3.10 or newer.
- Standard library only. No network access, credentials or external services.
- CSV and JSON are read/written as UTF-8. Source positions are 1-based line or
  paragraph/sentence locators.

## Install and run

Copy this directory to `/skills/weekly-skill` (the evaluator's mount point), or
run it in place:

```bash
python scripts/run.py --input /input/input.json --task /input/task.md \
  --out /app/output --work /app/work
python scripts/validate.py --input /input/input.json \
  --result /app/output/result.json --report /app/output/validation.json
python scripts/selftest.py
```

`--input` accepts a file or a directory. A directory resolves `input.json` first
and `case.json` second; `/input/case.json` remains supported. If `/input/task.md`
is absent, omit `--task` or pass `examples/none.md`. The scripts also accept
local paths for development. Run from another working directory with absolute
paths.

## Files

- `SKILL.md` - entry point, workflow and decision rules
- `SUBMISSION.md` - task, design and honest effect statement
- `scripts/run.py` - main deterministic entry point
- `scripts/core.py` - shared document, text, contract and artifact helpers
- `scripts/provenance.py` - source-card metadata, evidence verification and
  abbreviation-full form pairing
- `scripts/validate.py` - independent structural, provenance and contract checks
- `scripts/selftest.py` - synthetic end-to-end tests
- `references/method.md` - decision rules and thresholds
- `references/output-contract.md` - fields, invariants and status semantics
- `references/failure-modes.md` - empty, missing, conflict, unread and evidence-gap cases
- `examples/mini_case.json` + `examples/glossary.md` - original synthetic input
- `examples/expected.md` - original synthetic expectations
- `examples/provenance_case/` - second synthetic fixture for `input.json`,
  source cards, evidence verification and abbreviation pairing
- `examples/none.md` - absent-task placeholder

## Key additions in v1.1

1. **Input discovery.** A directory input resolves `input.json` or `case.json`;
   nested `terms` / `library` lists and dict-of-dicts glossaries are parsed; nested
   sibling case directories are not mixed into the current case.
2. **Per-term provenance and confidence.** `evidence.json` stores source ID,
   locator, exact quote, `quote_verified`, reading scope and match type. Terms
   carry `evidence_level` A-D, `quote_status`, `confidence_basis` and
   `review_status`. Explicit evidence records are preferred and verified against
   supplied cards.
3. **Abbreviation-full form pairing.** A pair is linked only when both forms
   co-occur in a supplied source; the link records its own locator and change.
   `aliases` receives the alternate form.
4. **Source de-duplication.** A source card and its `sources.json` record count
   as one literature source; a separate `input_files` manifest records hashes.
5. **Coverage and gaps.** `result.json` includes `coverage` and `source_summary`;
   `summary.md` and `run-log.json` expose read scope, evidence gaps, unread
   sources, maintenance requests and unfinished items.
6. **Contract self-check.** `validate.py` checks `output_contract` fields,
   required fields, term/evidence/pending/change relations, verified quotes,
   abbreviation attestation, stats and table mirrors.

## Output contract

`result.json` preserves `case.json.output_contract` verbatim, fills recognized
keys, sets unknown keys to `null` and lists them in
`contract_compliance.unmapped`. See `references/output-contract.md`.

## Limits

- Does not search the web, read paywalled papers or verify a term against an
  external standard.
- Does not machine-translate or infer a target from context.
- Cannot resolve a genuine terminological conflict; it presents candidates.
- Inline and abbreviation extraction are conservative and may miss pairs written
  without a delimiter or with a non-standard acronym pattern.
- Exact quote verification normalizes whitespace only; a paraphrase is not a
  verified quote.

## Maintenance

- The detector and rules are deterministic; changing a rule requires updating
  `references/method.md`, `validate.py` and the synthetic examples together.
- Keep the package under 50 UTF-8 text files, 500 KB per file and 2 MB total.
- Never add a PDF, DOCX, image, credential or prepared formal-case answer.
- Re-run `selftest.py` after any rule change; a rule change that breaks the
  synthetic expectations must be explained in the change record.

## Reproduce the synthetic checks

```bash
python scripts/selftest.py
python scripts/run.py --input examples/provenance_case \
  --task examples/provenance_case/task.md --out /tmp/term-bank-demo
python scripts/validate.py --input examples/provenance_case \
  --result /tmp/term-bank-demo/result.json --report /tmp/term-bank-demo/validation.json
```

On Windows replace `/tmp/...` with a local temporary directory.
