# SUBMISSION

## 好任务

The Skill is for a discussion that is already written but has accumulated cautious filler. The input is the manuscript plus research records and edit requirements; the output is a complete revised draft, a diff and a per-span rationale. It does not draft from scratch, judge whether a request should trigger editing, translate, or touch protected text.

Why this is worth doing: The failure mode is asymmetric: deleting a real design boundary can reverse the paper's meaning, while leaving a vague caveat only costs clarity. The Skill therefore makes the keep decision first and requires evidence before any removal.

## 好作品

`SKILL.md` defines the taxonomy and the keep-first rule. `scripts/defensive.py` contains the shared detector and sentence-wise editor. `scripts/run.py` locates the text and evidence, decides each span, applies edits with a number/citation guard, writes the diff and rationale, and checks retention. `scripts/validate.py` re-reads the original and revised text, checks counts, fidelity and remaining redundant spans. `scripts/selftest.py` runs the synthetic case, a number-bearing blocked deletion, empty input and missing input.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic eight-sentence case, `selftest.py` prints `SELF-TEST PASS`: seven spans are decided (five removals, one rewrite, one retained limitation), all 38%, 82%, 10 mg/L and 30 min values survive, and no redundant span remains. A caveat containing `3 batches` is blocked rather than deleted, and the case becomes `partial`. These are synthetic checks only.

Limitations that remain: Does not verify whether a limitation is scientifically complete; it checks whether the manuscript's claim is supported by the supplied records. Lexical detection can miss implicit hedging and field-specific cautious phrasing. Does not rewrite the scientific argument or add new limitations. A blocked edit leaves a redundant span in place; this is intentional when removing it would lose a number or citation.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
