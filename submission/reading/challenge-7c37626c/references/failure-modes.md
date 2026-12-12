# Failure modes

## No formula representation

This is the organizer's third-case branch.

| Situation | Action |
|---|---|
| No MathML, no LaTeX, no equation text, no reproducible values | `status: partial`, `insufficient_evidence: true` |
| Prose describes a relation but no formula is printed | do not reverse-engineer; missing formula recorded |
| Only a metric and a condition are given | report them as stated; no fabricated derivation or numeric substitution |
| Unknown value in a check | check `insufficient`, no zero |

`missing` names "formula representation" and "reproducible numeric data".
`summary` says the snapshot is insufficient for extraction/verification.

## Malformed or missing MathML

| Situation | Action |
|---|---|
| XML not well-formed | skip file; uncertainty; fall back to PDF/case |
| `<math>` without ID | generated `eq-NNN`; label falls back to ID |
| Nested `<math>` | only outer root used |
| Only `publisher-source.xml` | used as fallback if no curated formula file |
| MathML with Content MathML semantics | presentation subtree used; annotation ignored |
| Huge MathML | stored; file size limit applies |

## PDF reconstruction

| Situation | Action |
|---|---|
| Equation rendered as an image | no OCR; no equation invented |
| Line wraps across lines | each line treated separately; possibly split equation; flagged |
| Fraction bar not in text | linear `a/b` or plain tokens; ambiguity note |
| Superscript lost | plain text; ambiguity note |
| Display line mixed with prose | only short lines with relation symbols; long prose skipped |
| Several equations on one line | one equation object; reviewer may split |

## Symbols and units

| Situation | Action |
|---|---|
| Symbol defined in a figure/caption not supplied | `origin: unknown`; no commonsense unit |
| Definition uses an unlisted phrasing | missed -> unknown; check insufficient |
| Unit missing | `unit: null`; dimension check insufficient |
| Unit compound (`m/s^2`, `mg/L`) | parsed recursively |
| Unit unknown to the table | `unit` retained; dimension check insufficient |
| Symbol means different things in two equations | one entry with both `equation_ids`; reviewer must disambiguate |
| Range not reported | `range: null`; no invented bounds |

## Checks

| Situation | Action |
|---|---|
| Unknown equation id | `insufficient`, reason recorded |
| Missing `values` | numeric check `insufficient` |
| Wrong expected value | `fail` retained; target not edited |
| Parse error | `error`; no result invented |
| Dimension mismatch inside one side | `fail` |
| Unknown unit | `insufficient` |
| Limit does not exist | `fail` (zoo/nan/oo) |
| Identity not zero | `fail`; not called a proof |
| Unsupported check type | `insufficient` |
| Check passes | consistency only; `proof: false` |

## Status and validation

| Situation | Action |
|---|---|
| Equations + all checks pass | `ok` |
| Any fail/error/insufficient | `partial` |
| No equations | `partial`, `insufficient_evidence: true` |
| No checks supplied | `ok`, uncertainty that verification was not requested |
| Validator finds duplicate id | fix extraction; never renumber blindly |
| Validator finds bad MathML | fix conversion/source; do not delete the equation silently |
| Validator finds proof claimed | set `proof: false` / `proof_claimed: false` |
| Contract asks for a proof | not produced; consistency test and explicit disclaimer |

## Scientific honesty

- A dimensional pass does not prove a formula; a dimensional fail does not always
  disprove it (an omitted constant can be dimensionless).
- A numeric pass only tests the supplied values; it can pass with wrong physics.
- A limit pass tests one path; domain/branch issues remain.
- Missing definitions are reported, not filled with textbook knowledge.
- The output never says "verified" without naming the check and its inputs.
