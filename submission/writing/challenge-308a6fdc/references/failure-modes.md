# Failure modes

challenge-308a6fdc

| # | Situation and behaviour |
|---|---|
| 1 | No materials: write `status: empty`, keep `manuscript.md` empty, list `materials` in `missing`, and do not invent a draft. |
| 2 | Unreadable docx or PDF: record the file in `sources` with `status: unreadable`; continue with the readable materials and mark `status: partial`. |
| 3 | Outline names a section with no material: write a visible `[AUTHOR INPUT NEEDED: section]` placeholder and list it in `missing`. |
| 4 | Citation key is named but no reference record exists: write `[CITATION NEEDED: key]`, never fabricate a DOI, year or author. |
| 5 | Agent-supplied `--edits` adds an unsupported number: keep the text but mark that sentence `unsupported`; `validate.py` exits 1. |

## General rules

- Write a partial `result.json` before raising; never leave the output directory
  without a status.
- Distinguish `empty` (nothing to do) from `error` (input could not be read) and
  from `partial` (some work succeeded).
- A missing optional field is not an error; a missing required fact is recorded
  in `missing`, not guessed.
- A conflict between two supplied sources is recorded in `uncertainty`; the
  script does not silently choose one.
- Permission failures, unreadable archives and missing engines are reported as
  software state, not as scientific findings.
- The Skill never makes a network call and never asks for a credential.
