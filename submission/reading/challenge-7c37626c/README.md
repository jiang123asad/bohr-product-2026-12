# Equation structure and consistency

Extract equations from publisher MathML, case LaTeX or PDF text; ground every
symbol in a quoted definition with unit and range; run dimensional, numeric and
limiting-case checks with SymPy. The output keeps the MathML alongside the LaTeX
so structure can be checked, and never claims a proof.

Submission for `challenge-7c37626c` (Bohr Product 2026-12, equation parsing).

## Quick start

```bash
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
```

Requirements: Python 3.10+, SymPy 1.10+ (checks). Optional PyMuPDF/pypdf/poppler
for PDF text.

## What it does

1. Finds `artifacts/source-formulas.xml` (MathML) first; falls back to
   `publisher-source.xml`, case-supplied equations, then PDF text.
2. Converts presentation MathML to LaTeX (`mfrac`, `msup`, `msub`, `msqrt`,
   `mfenced`, `mtable`, Greek/operators), keeping the original MathML and the
   nearest `id`/`xml:id` + `<label>`.
3. Reconstructs PDF display lines conservatively, marking them
   `origin: pdf_text_reconstruction`, confidence 0.35 and ambiguity notes.
4. Builds a symbol table: definition quote, unit, range, origin
   (`explicit`/`context`/`unknown`), page/paragraph/char-span locator.
5. Runs case checks:
   - dimensional consistency from `symbol_units`;
   - numeric substitution with tolerance;
   - symbolic limits and identities.
6. Writes `result.json`, `equations.json`, `equations.tex`, `symbols.csv`,
   `checks.json`, `report.md`.

`proof_claimed` is always `false`; every check has `proof: false`. Passing means
"consistent under the supplied units and values", not "the derivation is true".

## Missing-formula branch

If the snapshot has no formula representation (no MathML/LaTeX/equation text),
the result is `partial` with `insufficient_evidence: true`, and `missing` names
the absent formula representation and reproducible data. No formula or numeric
value is reverse-engineered. This is the required honest branch for the third
case described by the organizers.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | equations, symbols, verification, evidence, status |
| `equations.json` | equations + MathML + symbols + verification |
| `equations.tex` | LaTeX equations with labels |
| `symbols.csv` | symbol table with locators |
| `checks.json` | check inputs, computed, expected, status |
| `report.md` | readable report |

## Status rules

- `ok`: equations extracted and all supplied checks pass (or no checks were
  requested).
- `partial`: no equations, or any check fails/errors/is insufficient.
- Checks retained as findings; target values are never edited to force a pass.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | triggers, workflow, method, limits |
| `scripts/run.py` | MathML/PDF extraction, symbols, checks, artifacts |
| `scripts/validate.py` | structural and verification consistency checks |
| `scripts/selftest.py` | MathML + PDF + bad check + no-formula test |
| `scripts/reading_common.py` | shared IO/PDF/validation helpers |
| `references/method.md` | conversion, grounding, check semantics |
| `references/output-contract.md` | schema |
| `references/failure-modes.md` | missing formulas/units/parse errors |
| `examples/mini_case.json` | synthetic check case |
| `examples/mini_formulas.xml` | synthetic MathML |
| `examples/expected.md` | expected synthetic output |

## Self-check

```bash
python scripts/selftest.py
```

Expected: `SELF-TEST PASS`. The test creates three MathML formulas (`F=m·a`,
`E=mc²`, `v=d/t`), a definition paragraph, four checks (two dimensional, one
numeric, one limit), and one deliberately wrong numeric check. It verifies
LaTeX structure, symbol definitions/units, 3/3 good checks, `bad-num: fail` and
`status: partial`, a PDF-only reconstruction branch, the no-formula
`insufficient_evidence` branch, and `validate.py` exit 0.

## Limits

- Presentation MathML only; no Content MathML semantics.
- Matrices are `matrix`, not full aligned derivations.
- PDF reconstruction loses fraction/root/script structure; flagged.
- Symbol definitions are lexical; unusual phrasing -> unknown.
- Missing units/values are never filled from common knowledge.
- Dimension checks do not catch wrong numerical factors.
- No proof, no derivation invention, no OCR.

## Maintenance

Version 1.0.0. Add operators in `SYMBOL_MAP`, MathML tags in `mml_to_latex`,
units in `UNIT_DIMS`, check types in `run_check`; rerun `selftest.py`.

No credentials, no network, no author-specific files.
