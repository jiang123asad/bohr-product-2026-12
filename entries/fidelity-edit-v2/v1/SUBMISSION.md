# SUBMISSION

## 好任务

The Skill is for the revision step after an editor has marked passages in a manuscript. The input is the manuscript (Word `.docx` with numbered `E01 ...` paragraphs and yellow-highlighted expressions, or txt/md/json plus the target list); the output is a drop-in replacement draft, a diff and a span-level feature ledger. It only edits the numbered/highlighted target paragraphs, keeps unnumbered paragraphs verbatim, and does not decide whether a feature is worth fixing in context, draft new content, translate, or touch protected text.

Why this is worth doing: AI-like prose is easy to delete and hard to delete without changing the claim. A span-level ledger with explicit meaning-risk flags lets an author accept or reject each change instead of accepting a wholesale rewrite.

## 好作品

`SKILL.md` defines the feature taxonomy, target-reading rules and edit contract. `scripts/features.py` contains the deterministic detectors. `scripts/run.py` collects targets (explicit list, Word `E01 ...` numbered paragraphs with the label prefix preserved, highlighted paragraphs, or feature paragraphs), reads optional language/genre/tone/locked-scope/author-requirement settings into `config_used`, assigns ids, applies minimal rewrites, accepts whole-paragraph replacement via `/app/work/edits.json`, rebuilds the manuscript in place, records `scope_check`, and writes the ledger and diff. `scripts/validate.py` independently checks action validity, coverage, locked scope, number/citation equality and diff presence. `scripts/selftest.py` runs a six-target synthetic case, an agent override, empty/missing inputs and a synthetic docx with `E01`/`E02` labels, a yellow highlight and a read-only context paragraph.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic six-target case, `selftest.py` prints `SELF-TEST PASS`: 13 ledger rows are produced, 7 spans are rewritten, 5 are deleted and 1 target is flagged; the fidelity report finds no changed number or citation. On the synthetic docx, `run.py` finds targets `E01`, `E02` (numbered) and `E03` (highlighted only), preserves the `E01`/`E02` prefixes and the read-only context paragraph, keeps a configured `locked_targets` paragraph verbatim, and `validate.py` reports no error. These are synthetic checks only, not a formal-case score.

Limitations that remain: Rules are lexical and span-level; irony, field-specific rhetoric and long-range argument structure are outside their reach. Not a plagiarism checker, citation verifier or translator. Cannot guarantee that a rewrite is semantically identical; uncertain cases are flagged, not silently changed. Does not edit legal/medical safety text or reviewer-response letters.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
