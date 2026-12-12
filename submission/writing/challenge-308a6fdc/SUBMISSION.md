# SUBMISSION

## 好任务

The Skill is for the moment when a discussion or manuscript must be started from research records rather than from a blank page. The typical input is a set of findings, methods notes, limitations and an outline; the output is an editable Markdown manuscript plus a claim ledger that a co-author can audit. It deliberately does not handle literature search, external citation verification, LaTeX compilation or free paraphrasing of unsupplied claims.

Why this is worth doing: The hard part is not producing fluent paragraphs; it is keeping every number, condition and citation attached to the material that supports it. A draft that reads well but silently invents a result is worse than a shorter, traceable one.

## 好作品

`SKILL.md` defines the evidence contract. `scripts/run.py` performs unit extraction, classification, section assignment, composition, ledger construction and number/citation checks. `scripts/core.py` provides shared document discovery, docx text extraction, sentence splitting and result helpers. `scripts/validate.py` independently re-reads the input and checks coverage and provenance. `scripts/selftest.py` runs a synthetic case, a missing-input case and an explicitly empty-materials case.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic seven-material case, `selftest.py` prints `SELF-TEST PASS`: six sections are produced, every draft sentence has a ledger row, and the validator finds no unsupported number or citation. The missing-input case returns `status: error`; the empty-materials case returns `status: empty` without inventing text. These are synthetic checks only, not a benchmark or a formal-case score.

Limitations that remain: Does not search the web, resolve citations against external databases, or verify a DOI. Does not paraphrase freely; fluent rewriting would break the one-sentence-to-one-material audit trail. Does not compile LaTeX or produce a PDF. Cannot recover text from a scanned PDF without an optional text layer or pypdf.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
