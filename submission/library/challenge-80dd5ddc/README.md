# Source-linked library QA — Skill package

`challenge-80dd5ddc`, Bohr Product 2026-12, Library track.

## What it does

Given a finite library and a question list, the Skill:

1. indexes each document into page/section/paragraph/sentence blocks;
2. resolves document versions and searches the latest version by default;
3. retrieves the best-matching passages with a lexical, explainable score;
4. answers extractively, with `source_id`, locator and verbatim quote on every
   sentence;
5. reports `not_in_library` with missing terms when no passage covers the
   question;
6. reports conflicting evidence instead of silently choosing a side;
7. optionally accepts an agent-written extract only after verifying every quote
   and locator.

## Quick start

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json
python scripts/selftest.py
```

Evaluator path: `/skills/weekly-skill/scripts/...`.

## Inputs

- `documents[]`: `document_id`, `path` or inline `text`, `title`, `version`,
  optional metadata.
- `questions[]`: strings or `{id, question}`.
- Optional `output_contract`.
- Files under `/input`: Markdown, text, CSV, JSON, TeX, HTML, DOCX; PDF if
  `pypdf` is installed.

## Outputs

`result.json`, `answers.md`, `evidence.csv`, `index.json`; `validation.json`
after validation. `result.json` includes per-question answers with sentence-level
citations, version groups, conflict records, counts and uncertainty.

## Dependencies

Python 3.10+, standard library. `pypdf` optional for PDF text extraction; without
it a PDF is honestly marked unreadable and cannot be cited.

## Limits

- Extractive only; no free-form synthesis.
- Lexical retrieval; synonyms absent from the query/documents can cause a false
  `not_in_library`.
- `not_in_library` is scoped to the supplied snapshot.
- Does not verify source correctness, retraction status, or publisher version
  beyond supplied metadata.
- No network or credentials.

## Maintenance

- Rules: `references/method.md`.
- Schema: `references/output-contract.md`.
- Failures: `references/failure-modes.md`.
- Run `scripts/selftest.py` after changing segmentation, scoring or thresholds.

## Synthetic example

`examples/mini_case.json` + `examples/fixtures/library/` are invented. They are
**not** a formal case answer. See `examples/expected.md`.

Version 1.0.0.
