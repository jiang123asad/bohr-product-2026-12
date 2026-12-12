# Failure modes

product-arena-07-865de7e4

| # | Situation and behaviour |
|---|---|
| 1 | No `.tex` and no manuscript: write `status: empty`; do not generate a template paper. |
| 2 | No TeX engine: `status: ok` only if static validation passes; `compilation.status` must say `not_attempted_no_engine`. |
| 3 | Compilation fails: keep `main.tex`, write the exit code and log tail, do not copy a stale or empty PDF, set `status: partial`. |
| 4 | Bibliography key missing: report it as an error; do not invent a reference. |
| 5 | Graphics file missing: report it; do not replace it with a placeholder image. |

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
