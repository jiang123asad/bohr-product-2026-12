---
name: latex-authoring-compilation
description: >-
  Repair or generate a compilable LaTeX manuscript while preserving the author's body text, declare the preamble, statically check references, labels, math and tables, and compile only when a real TeX engine is installed. Use when a task supplies a .tex project, asks for LaTeX authoring, fixes a broken build, or asks whether a PDF can be produced. Triggers include LaTeX repair, compile my paper, fix the .tex, preamble check, 编译 LaTeX, 修复 tex, 生成论文 PDF.
---

# LaTeX authoring, repair and honest compilation

A Skill for LaTeX projects that separates structural repair from content rewriting. It changes only defects it can name, records every change in a diff, and never claims a PDF exists when no engine ran.

## When to use

- A `.tex` file, a LaTeX project or a Markdown manuscript that must become LaTeX is supplied.
- The build is broken by a missing environment end, an unescaped ampersand, a duplicate label, a missing package or a missing citation key.
- The author wants a preamble report, a static validation report, a compilation report, or an honest statement that no engine is available.

Do not use when:

- The task is to rewrite the scientific argument; this Skill preserves body text.
- The task only needs a Markdown manuscript and no LaTeX.
- A binary PDF must be submitted in the package; the PDF is a runtime artifact only.

## Inputs

| Path | Content |
|---|---|
| `/input/case.json` | manuscript text or a path to `.tex`, bibliography, class/style files, engine preference, optional output_contract |
| `/input/task.md` | author constraints, section order, class and style requirements |
| `/input/materials/` | `.tex`, `.bib`, `.cls`, `.sty` and graphics files; support files are copied into the work directory, not into the submission package |

The schema varies. The script reads common aliases and nested keys, and never
invents a missing field. If `/input/task.md` conflicts with `case.json`, the
task file wins for scope and the case wins for facts; the conflict is recorded.

## Outputs

| File | Purpose |
|---|---|
| `main.tex` | repaired or generated LaTeX source |
| `preamble.json` | document class, packages, declared commands and engine |
| `compile_report.json / compile_report.md` | engine detection, command, exit code, log tail and PDF status |
| `changes.diff` | unified diff of every structural repair |
| `main.pdf` | runtime artifact written only after a successful compile; never shipped in the package |
| `result.json` | contract-preserving result with status, compile state and uncertainty |

All paths are under `/app/output`. `result.json` always contains `case_id`,
`challenge_id`, `status`, `output_contract`, `summary`, `artifacts`, `evidence`,
`uncertainty`, `missing`, `sources`, `change_records` and `validation`.

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
python "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work

python "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json

python "$SKILL_DIR/scripts/selftest.py"
```

`run.py` writes a complete baseline before any optional agent pass. If time is
short, the baseline is still a usable deliverable. `validate.py` exits 1 on a
structural error and prints a JSON report. `selftest.py` uses only the synthetic
example in `examples/`.

## Method / rubric

1. Locate the `.tex` entry point from `main_file`, `tex`, `manuscript_file`, a lone `.tex`, or the longest `.tex` in the materials. Copy `.bib`, `.cls`, `.sty` and graphics next to it.
2. Static-check brace balance, `\begin`/`\end` pairs, math delimiters, `\ref`/`\label` pairs, citation keys against `.bib`, graphics paths, and unescaped `&` outside tables.
3. Repair structural defects only: add a missing `\end`, comment a duplicate label, escape a stray `&`, add a missing `documentclass` or document environment, and add packages that the body actually uses (`booktabs`, `graphicx`, `amsmath`, `amssymb`, `siunitx`).
4. Record each repair as a diff hunk with a rule id and a locator. Do not rewrite a sentence to make the build pass.
5. Detect `latexmk`, `pdflatex`, `xelatex` and `lualatex` in that order. If an engine exists, compile in a temporary directory with a timeout, capture the log, and copy the PDF to `out/main.pdf` only when the exit code is zero and the PDF exists.
6. If no engine exists, write `compilation.status: not_attempted_no_engine`, keep `main.pdf` absent, and state that the source passed static checks only.
7. Re-run static checks after repair; compare the content projection before and after to ensure no body sentence disappeared.

Thresholds and status rules:

| Rule | Value |
|---|---|
| Engine detection | `shutil.which` for latexmk, pdflatex, xelatex, lualatex |
| Compile timeout | 120 seconds per attempt |
| PDF condition | exit code 0 and a non-empty PDF; otherwise no `main.pdf` |
| Static validation | braces, environments, math, refs, labels, bib keys, graphics, ampersands |
| Status ok | static checks pass and either compilation succeeded or no engine is installed |

## Failure handling

- No `.tex` and no manuscript: write `status: empty`; do not generate a template paper.
- No TeX engine: `status: ok` only if static validation passes; `compilation.status` must say `not_attempted_no_engine`.
- Compilation fails: keep `main.tex`, write the exit code and log tail, do not copy a stale or empty PDF, set `status: partial`.
- Bibliography key missing: report it as an error; do not invent a reference.
- Graphics file missing: report it; do not replace it with a placeholder image.

## Limits

- Cannot guarantee visual layout, font availability or page count without a local engine.
- Does not install TeX Live or download packages.
- Does not rewrite scientific content or resolve missing references.
- The development environment has no TeX engine; the self-test verifies the honest no-engine path.

## Minimal example

`examples/mini.tex` is synthetic and intentionally broken: a missing `\end{itemize}`, an unescaped `&`, a duplicate `\label{sec:intro}` and a `\toprule` that needs `booktabs`. The expected repair keeps every body sentence, adds the missing end and package, records four diff hunks, and reports `not_attempted_no_engine` when no engine is installed.

The example is labelled `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`. It is a
test fixture, not a prepared answer for any fixed case.
