---
name: equation-structure-and-consistency
description: >-
  Extract research-paper equations from publisher MathML, case-supplied LaTeX or
  PDF text; ground every symbol in a source definition with unit and range; and
  run dimensional, numeric and limiting-case consistency checks. Use when a task
  asks for LaTeX/MathML recovery, a variable table, derivation prerequisites, or
  equation verification. Triggers: 公式解析, 公式识别, LaTeX, MathML, 变量表,
  符号一致性, 量纲检查, 代入验算, 公式复核, equation extraction.
---

# Equation structure and consistency

Renders MathML to LaTeX, reconstructs PDF display lines conservatively, grounds
symbols in quoted definitions, and tests dimensional/numeric/limit consistency
with SymPy. It never claims a proof and never invents a missing formula or a
numeric value.

## When to use

- A paper/XML supplies equations and the task asks for LaTeX/MathML, a symbol
  table, derivation assumptions, or verification.
- A publisher JATS file has `<disp-formula>`/`<math>` with IDs.
- A case supplies check targets (symbol units, values, limits).
- A PDF has display lines but no formula representation; the task tolerates a
  clearly flagged linear reconstruction.

Do not use for: proving theorems, deriving a formula that the snapshot does not
contain, OCR of equation images without a text layer, or numerical solution of
PDEs (use the numerical-methods Skill).

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | usually | case id, optional `checks`, `equations`, `output_contract` |
| `/input/artifacts/source-formulas.xml` | preferred | MathML subset with source IDs |
| `/input/artifacts/publisher-source.xml` | optional | raw publisher XML (fallback only) |
| `/input/*.pdf` | optional | equation text layer |
| `/input/*.txt`/`*.md` | optional | symbol definitions |
| `/input/task.md` | optional | requested checks/scope |

Input priority for formulas:

1. MathML (`source-formulas.xml`, other XML with `math`);
2. case-supplied `equations`/`formulas` (LaTeX or text);
3. PDF display-line reconstruction.

If no formula representation exists, return `partial` with
`insufficient_evidence: true`; do not reverse-engineer from prose or fill `0`.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | equations, symbols, verification, locators, status |
| `equations.json` | equations + MathML + symbols + verification bundle |
| `equations.tex` | one `equation` environment per equation, with label |
| `symbols.csv` | symbol, definition, unit, range, origin, equation ids, locator |
| `checks.json` | every check with input, computed, expected, status, error |
| `report.md` | readable equations, symbol table, checks, limits |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill

python "$SKILL_DIR/scripts/run.py" --input /input --task /input/task.md \
  --out /app/output --work /app/work

python "$SKILL_DIR/scripts/validate.py" --input /input \
  --result /app/output/result.json --report /app/output/validation.json
```

One deterministic run. Optional check targets are read from the case; no second
stage and no manual answer file.

### Check schema

```json
{"id": "dim-F", "type": "dimension", "equation_id": "eq-F", "lhs": "F", "rhs": "m*a",
 "symbol_units": {"F": "N", "m": "kg", "a": "m/s^2"}}

{"id": "num-F", "type": "numeric", "equation_id": "eq-F", "expression": "m*a",
 "values": {"m": 2, "a": 5}, "expected": 10, "tolerance": 1e-9}

{"id": "lim-sinc", "type": "limit", "expression": "sin(x)/x", "symbol": "x",
 "point": 0, "expected": 1}

{"id": "id-1", "type": "identity", "lhs": "sin(x)^2 + cos(x)^2", "rhs": "1"}
```

Aliases: `kind`/`check_type` for `type`; `equation` for `equation_id`;
`substitution`/`numerical` for numeric; `limiting`/`limit_case` for limit;
`symbolic`/`equivalence` for identity.

## Method

### 1. MathML to LaTeX

The converter walks the MathML tree by local tag, ignoring namespace prefixes:

| MathML | LaTeX |
|---|---|
| `mi`, `mn` | symbol/number; multi-letter identifiers -> `\mathrm{}` |
| `mo` | operator map (`×`, `·`, `−`, `≤`, `∑`, `∫`, Greek, `°`) |
| `mfrac` | `\frac{num}{den}` |
| `msup` | `{base}^{sup}` |
| `msub` | `{base}_{sub}` |
| `msubsup` | `{base}_{sub}^{sup}` |
| `msqrt` | `\sqrt{...}` |
| `mroot` | `\sqrt[index]{...}` |
| `mfenced` | `\left(...\right)` |
| `mtable` | `\begin{matrix}...\end{matrix}` |
| `semantics` | first child (presentation), annotation ignored |

The equation ID comes from the nearest ancestor `id`/`xml:id`
(`<disp-formula id="eq-1">`). The label comes from a sibling/ancestor `<label>`
or falls back to the ID. The original MathML is retained, so a reviewer can
compare structure rather than trust the LaTeX string.

### 2. PDF reconstruction

A line is a candidate when it:

- contains `=`, `<`, `>`, `≤`, `≥` or `≈`;
- is at most 180 characters and has at most 12 words of 4+ letters;
- is not a DOI/URL/figure/table/reference line.

Unicode Greek/operators/superscripts/subscripts are mapped to LaTeX. Because
line text loses fraction bars and script placement, every reconstructed equation
has `origin: "pdf_text_reconstruction"`, `confidence: 0.35` and at least one
ambiguity note. It is never presented as an authoritative transcription.

### 3. Symbols and definitions

Symbols come from LaTeX single letters and Greek commands. For each symbol, the
text is searched for:

- `X is/denotes/represents/stands for ...`
- `where X is/= ...`
- `X = ...`
- `X (unit) is/denotes ...`

The first hit supplies `description`, `definition_quote`, `page`,
`paragraph_id` and `char_span`, with `origin: "explicit"` and confidence 0.8.
If the symbol appears in nearby text but no definition pattern matches, it gets
`origin: "context"`, confidence 0.3. Otherwise `origin: "unknown"` and
`description: "not defined in the supplied text"`.

Unit extraction prefers a numeral+unit in the definition; otherwise `in N`,
`in kg`, `in m/s^2` patterns. A unit is only recorded when it is literally in the
definition; it is never filled from common knowledge. Range patterns such as
`[0, 1]` or `(0, 1)` are copied when present.

### 4. Checks

| Type | Method | Pass condition |
|---|---|---|
| `dimension` | map units to SI dimensions; propagate through `Add`/`Mul`/`Pow`; compare sides | dimensions equal; unknown units -> insufficient |
| `numeric` | SymPy substitute values and evaluate | abs error <= tolerance or rel error <= rel_tolerance |
| `limit` | `sympy.limit(expr, symbol, point, dir)` | equal to expected; no expected -> finite limit |
| `identity` | `simplify(lhs - rhs)` | difference is 0 |

Dimension vectors use kg, m, s, A, K, mol, cd. `N` = kg·m·s⁻², `J` =
kg·m²·s⁻², `Pa` = kg·m⁻¹·s⁻², `W` = kg·m²·s⁻³, `V` = kg·m²·s⁻³·A⁻¹.
Compound units (`m/s^2`, `mg/L`) are parsed recursively.

Every check result has `proof: false`; the top level has `proof_claimed: false`.
A passing check means "consistent under the supplied units/values", not "the
paper is correct". A failing check is retained as a finding; it does not get
"fixed" by changing the target.

### 5. Status

| Condition | Status |
|---|---|
| no equations | `partial`, `insufficient_evidence: true` |
| equations, all checks pass | `ok` |
| equations, any fail/error/insufficient | `partial` |
| equations, no checks supplied | `ok`, with uncertainty that verification was not requested |
| unreadable XML/PDF | skip that source; `partial` if none remain |

Missing formula representation is a valid branch, not a failure to hide: the
output says the snapshot is insufficient and lists the missing objects.

## Contract handling

`output_contract` is preserved verbatim. Aliases: `equations`/`formulas` ->
`equations`; `symbols`/`variables` -> `symbols`; `checks`/`verification` ->
`verification`; `derivation`/`latex`/`mathml` -> `equations`. Unknown keys
become `null` and are listed in `contract_compliance.unmapped`.

## Failure handling

| Situation | Action |
|---|---|
| No MathML/LaTeX/equation text | `partial`, `insufficient_evidence: true`; no reverse engineering |
| MathML malformed | skip that file; record uncertainty |
| Formula file absent, publisher XML present | use publisher XML as fallback |
| PDF has only images | no OCR; no equations invented |
| Symbol undefined | `origin: unknown`, no unit; check returns insufficient, not pass |
| Unit missing | check insufficient; no commonsense unit filled |
| Values missing | numeric check insufficient; no zero imputation |
| SymPy parse error | check `error`, status partial; no fabricated result |
| Check references unknown equation | check `insufficient`, reason recorded |
| Identity check fails | retain failure; do not call it a proof |
| Check target conflicts with paper | report both; do not overwrite |

## Limits

- MathML conversion covers presentation MathML, not every Content MathML
  semantic.
- Matrices are rendered as `matrix`, not aligned multi-line derivations.
- PDF reconstruction loses fractions, roots and script placement; flagged.
- Symbol extraction is lexical; a definition phrased without a pattern can be
  missed and reported as unknown.
- Units from adjacent text are not inferred; missing units stay missing.
- Dimensional analysis checks dimensions, not numerical factors or sign.
- A passing numeric check can pass with wrong physics if the supplied values are
  wrong; it is not a peer review.
- No proof, no derivation invention, no theorem proving.

## Minimal example

`examples/mini_case.json` + `examples/mini_formulas.xml` are labelled
**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER**. The formula is `F = m·a`,
with `F` in N, `m` in kg, `a` in m/s². Three checks: dimensional consistency,
`m=2, a=5 -> 10`, and `lim sin(x)/x = 1`.

Expected: 1 equation, 3 symbols (`F`, `m`, `a`; all explicit), 3/3 checks pass,
`status: ok`. See `examples/expected.md`.

```bash
python "$SKILL_DIR/scripts/run.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --out /tmp/mini_eq --work /tmp/mini_eq_work
python "$SKILL_DIR/scripts/validate.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --result /tmp/mini_eq/result.json
```

## Files

```
SKILL.md
scripts/run.py                 MathML/PDF extraction, symbols, SymPy checks, artifacts
scripts/validate.py            equation/symbol/check integrity checks
scripts/selftest.py            MathML + PDF + bad check + no-formula test
scripts/reading_common.py      shared IO/PDF/validation helpers
references/method.md           conversion, symbol grounding, check semantics
references/output-contract.md  schema and invariants
references/failure-modes.md    missing formulas, units, parse errors
examples/mini_case.json        synthetic check case
examples/mini_formulas.xml     synthetic MathML
examples/expected.md           expected synthetic output
```

Version 1.0.0. Python 3.10+. Requires SymPy for checks; PyMuPDF/pypdf/poppler
optional for PDF text.
