# Method: extraction, symbol grounding and consistency checks

## 1. Source priority

| Priority | Source | Origin label | Structure retained |
|---|---|---|---|
| 1 | `artifacts/source-formulas.xml` | `mathml` | full MathML + ID/label |
| 2 | other XML with `<math>` | `mathml` | full MathML |
| 3 | `publisher-source.xml` (fallback if no primary formula) | `mathml` | full MathML |
| 4 | `case.equations`/`formulas` | `case_supplied` | LaTeX/MathML supplied |
| 5 | PDF text lines | `pdf_text_reconstruction` | linear text only |

A case with no formula at any priority returns `partial` and
`insufficient_evidence: true`. It does not parse prose into an equation and does
not fill a numeric result with 0.

## 2. MathML conversion

The converter uses local tag names, so `m:math`, `mml:math` and default-namespace
MathML all work.

```
math      -> concatenation
mrow      -> concatenation
mi        -> symbol (multi-letter -> \mathrm{...})
mn        -> number
mo        -> operator map
mtext     -> \text{...}
mfrac     -> \frac{num}{den}
msup      -> {base}^{sup}
msub      -> {base}_{sub}
msubsup   -> {base}_{sub}^{sup}
msqrt     -> \sqrt{...}
mroot     -> \sqrt[index]{...}
mfenced   -> \left<open> ... \right<close>
mtable    -> \begin{matrix} ... \end{matrix}
semantics -> first child
annotation/annotation-xml -> ignored
```

Operator map includes `×`, `·`, `−`, `±`, `≤`, `≥`, `≠`, `≈`, `∞`, `∑`, `∏`,
`∫`, `∂`, `∇`, `√`, `∈`, `⊂`, `→`, `∼`, `∝`, `°`, `µ/μ` and Greek letters.

ID resolution: nearest ancestor with `id` or `xml:id`. Label resolution: nearest
`<label>` child or sibling, else the ID. The raw MathML is stored, so a reviewer
can verify the conversion.

**Known conversion limits:** alignment/line-break elements are flattened;
Content MathML semantics are not interpreted; tables become a simple matrix;
spacing commands are approximate.

## 3. PDF reconstruction

Candidate lines contain a relation symbol and are short:

- <= 180 chars;
- <= 12 words of 4+ letters;
- not DOI/URL/Figure/Table/reference lines.

Unicode superscripts (`²`, `⁻¹`) and subscripts (`₀`) become `^{...}`/`_{...}`;
Greek and operators map to LaTeX; `a/b` becomes `\frac{a}{b}` when both sides are
simple identifiers.

Every PDF equation records:

```json
{"origin": "pdf_text_reconstruction", "confidence": 0.35,
 "reconstruction": true,
 "ambiguities": ["plain text line: superscript/subscript/fraction structure may be lost"]}
```

A PDF line is a hypothesis about structure, not a transcription. When MathML is
available, PDF equations are still emitted but are not used for checks unless
the case references their IDs.

## 4. Symbol grounding

Symbols are extracted from LaTeX:

- single Latin letters not part of a command;
- Greek commands (`\alpha`, `\beta`, ..., `\Omega`).

For each symbol, patterns are tried in order against every paragraph/sentence:

1. `X is|denotes|represents|stands for|refers to <description>`
2. `where X is|= <description>`
3. `X = <description>`
4. `X (<unit>) is|denotes|represents`

First hit:

```json
{"symbol": "F", "description": "force in N", "unit": "N", "range": null,
 "origin": "explicit", "definition_quote": "...", "page": 2,
 "paragraph_id": "p002-b003", "char_span": [0, 40],
 "equation_ids": ["eq-F"], "confidence": 0.8}
```

Unit rules:

- if the definition contains a number + unit, use that unit;
- else if it contains `in N`, `in kg`, `in m/s^2`, use that;
- otherwise unit is `null`. No commonsense unit is inserted.

Range: first interval `[a, b]` or `(a, b)` in the same sentence.

If the symbol occurs in text but no pattern matches: `origin: "context"`,
confidence 0.3. If it does not occur outside the formula: `origin: "unknown"`,
description "not defined in the supplied text". An unknown symbol makes a
dimension check `insufficient`, never `pass`.

## 5. Checks

### Dimension

Units map to exponent vectors over kg, m, s, A, K, mol, cd:

```
N  = kg·m·s^-2
J  = kg·m^2·s^-2
W  = kg·m^2·s^-3
Pa = kg·m^-1·s^-2
V  = kg·m^2·s^-3·A^-1
Hz = s^-1
mg/L = kg·m^-3
```

`dim_of_expr` propagates:

- number -> dimensionless;
- symbol -> unit vector, or `unknown`;
- add -> all terms must share a dimension, else `mismatch`;
- multiply -> add exponents;
- power -> multiply exponents (numeric exponent only);
- sin/cos/tan/exp/log -> argument must be dimensionless, result dimensionless;
- sqrt -> halve exponents.

Pass if both sides have identical vectors. Missing unit -> `insufficient` with
the symbol names. Internal add mismatch -> `fail`.

### Numeric

`expression` is parsed with SymPy after `^` -> `**`. `values` are substituted;
`expected` is compared with `tolerance` (absolute) or `rel_tolerance`.

Pass if either error bound holds. The computed value, expected value, absolute
and relative errors are stored. A parse/eval error -> `error`, not a pass.

### Limit

`limit(expr, symbol, point, dir)`; `direction` defaults to `"+-"` (both sides).
With `expected`, compare symbolically; without, pass only for a finite limit
(not `zoo`, `nan`, `±oo`).

### Identity

`simplify(lhs - rhs) == 0`. A pass is symbolic equivalence under SymPy's default
assumptions, not a proof in the paper's mathematical setting (domain, branches,
regularization are not checked).

### Proof semantics

Every check has `proof: false`; the result has `proof_claimed: false`. The
`method` string says "sympy consistency test; not a proof". A failed check stays
failed; the Skill does not adjust the target to make it pass.

## 6. Status and coverage

| Condition | Status |
|---|---|
| no equations | `partial`, `insufficient_evidence: true` |
| equations + all checks pass | `ok` |
| equations + any fail/error/insufficient | `partial` |
| equations + no checks supplied | `ok` with uncertainty |
| all equations reconstructed from PDF | `ok` (if checks pass) but uncertainty says structure may be lost |

Counts: `equations`, `symbols`, `checks`, `pass`, `fail`. `verification` also has
`insufficient`, `error`, `checks_requested`, `checks_executed`, `proof_claimed`.

## 7. Boundary cases

- **Formula with no ID:** ID is generated `eq-NNN`; label falls back to the ID.
- **Nested math:** only the outermost `<math>` is used.
- **Publisher XML only:** used if no `source-formulas.xml`; may contain formulas
  outside the curated subset.
- **Duplicate IDs:** first occurrence wins; a warning is advisable.
- **Matrix formula:** rendered as `matrix`; row/column alignment is approximate.
- **Equation with units inside:** units are not stripped from the LaTeX; symbol
  units come from definitions/checks.
- **No definitions in the snapshot:** symbols unknown; checks insufficient; no
  commonsense definitions.
- **Check equation ID absent:** check `insufficient` with reason, not silently
  attached to a different equation.
- **Numeric check with unit-bearing expected value:** SymPy cannot parse the
  unit; check errors; the reviewer must supply a bare number plus a unit field.
