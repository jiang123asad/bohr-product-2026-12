# Method and decision rules

product-arena-07-865de7e4

## Contract

A Skill for LaTeX projects that separates structural repair from content rewriting. It changes only defects it can name, records every change in a diff, and never claims a PDF exists when no engine ran.

## Pipeline

1. Locate the `.tex` entry point from `main_file`, `tex`, `manuscript_file`, a lone `.tex`, or the longest `.tex` in the materials. Copy `.bib`, `.cls`, `.sty` and graphics next to it.
2. Static-check brace balance, `\begin`/`\end` pairs, math delimiters, `\ref`/`\label` pairs, citation keys against `.bib`, graphics paths, and unescaped `&` outside tables.
3. Repair structural defects only: add a missing `\end`, comment a duplicate label, escape a stray `&`, add a missing `documentclass` or document environment, and add packages that the body actually uses (`booktabs`, `graphicx`, `amsmath`, `amssymb`, `siunitx`).
4. Record each repair as a diff hunk with a rule id and a locator. Do not rewrite a sentence to make the build pass.
5. Detect `latexmk`, `pdflatex`, `xelatex` and `lualatex` in that order. If an engine exists, compile in a temporary directory with a timeout, capture the log, and copy the PDF to `out/main.pdf` only when the exit code is zero and the PDF exists.
6. If no engine exists, write `compilation.status: not_attempted_no_engine`, keep `main.pdf` absent, and state that the source passed static checks only.
7. Re-run static checks after repair; compare the content projection before and after to ensure no body sentence disappeared.

## Thresholds

| Rule | Value |
|---|---|
| Engine detection | `shutil.which` for latexmk, pdflatex, xelatex, lualatex |
| Compile timeout | 120 seconds per attempt |
| PDF condition | exit code 0 and a non-empty PDF; otherwise no `main.pdf` |
| Static validation | braces, environments, math, refs, labels, bib keys, graphics, ampersands |
| Status ok | static checks pass and either compilation succeeded or no engine is installed |

## Boundaries

- The task is to rewrite the scientific argument; this Skill preserves body text.
- The task only needs a Markdown manuscript and no LaTeX.
- A binary PDF must be submitted in the package; the PDF is a runtime artifact only.

## Why these rules

The rules are deliberately conservative. A false positive (removing a
meaningful expression) is worse than a false negative (leaving a stylistic
problem), because the author can always remove more, but cannot recover a
deleted condition, number or citation. Every uncertain case is therefore
`flag`/`preserve`/`needs_review`, not an automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. Ids are assigned in input
order or sorted order, never from a random seed or wall-clock timestamp.
