# SUBMISSION

## 好任务

The Skill is for the revision step after an editor has marked specific spans. The input is the manuscript plus targets; the output is a replacement draft, a diff and a feature ledger. It does not decide whether a feature is worth fixing in context, draft new content, translate, or touch protected text.

Why this is worth doing: AI-like prose is easy to delete and hard to delete without changing the claim. A span-level ledger with explicit meaning-risk flags lets an author accept or reject each change instead of accepting a wholesale rewrite.

## 好作品

`SKILL.md` defines the feature taxonomy and edit contract. `scripts/features.py` contains the deterministic detectors. `scripts/run.py` collects targets, assigns ids, applies minimal rewrites, rebuilds the manuscript and writes the ledger and diff. `scripts/validate.py` independently checks action validity, coverage, number/citation equality and diff presence. `scripts/selftest.py` runs a six-target synthetic case, an agent override and empty/missing inputs.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic six-target case, `selftest.py` prints `SELF-TEST PASS`: 13 ledger rows are produced, 7 spans are rewritten, 5 are deleted and 1 target is flagged; the fidelity report finds no changed number or citation. These are synthetic checks only, not a formal-case score.

Limitations that remain: Rules are lexical and span-level; irony, field-specific rhetoric and long-range argument structure are outside their reach. Not a plagiarism checker, citation verifier or translator. Cannot guarantee that a rewrite is semantically identical; uncertain cases are flagged, not silently changed. Does not edit legal/medical safety text or reviewer-response letters.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
