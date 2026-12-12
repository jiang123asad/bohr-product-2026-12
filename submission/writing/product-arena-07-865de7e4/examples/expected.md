> SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER

# Synthetic expected output

Input: `examples/mini.tex` and `examples/mini_case.json`.

Expected `result.json`:

- `status: ok`
- `compilation.status: not_attempted_no_engine` in this environment.
- `preamble.packages` includes `booktabs`; the document class is `article`.
- `changes.diff` records four repairs: missing `\end{itemize}`, escaped `&`,
  duplicate label commented, and the added `booktabs` package.
- No `main.pdf` exists.

Expected artifacts: `main.tex`, `preamble.json`, `compile_report.json`,
`compile_report.md`, `changes.diff`.

`python scripts/selftest.py` must print `SELF-TEST PASS`. This is a synthetic
example, not a formal case answer.
