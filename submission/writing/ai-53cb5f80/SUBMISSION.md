# SUBMISSION

## 好任务

The Skill is for the editorial triage step before rewriting. The input is a manuscript plus script-flagged candidates; the output is a decision table that says which candidates are real problems, which are optional and which must be protected. It does not produce a revised manuscript or make a style judgment for the author.

Why this is worth doing: A detector can flag every triad and every dash, but editing all of them damages definitions, method order and scope. Separating the formal hit from the contextual decision is the difference between a useful editor and a blunt filter.

## 好作品

`SKILL.md` defines the decision table and protected functions. `scripts/features.py` provides the candidate detector. `scripts/run.py` annotates sections, assigns functions, applies type-specific rules, merges duplicate em-dash decisions and writes the table. `scripts/validate.py` checks decision validity, coverage, reason codes and the no-rewrite invariant. `scripts/selftest.py` runs the twelve-candidate synthetic case and empty/missing inputs.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic twelve-candidate case, `selftest.py` prints `SELF-TEST PASS`: 12 candidates produce 12 decisions with 7 must_fix, 1 optional and 4 preserve; every row has a locator and a reason, and no manuscript is rewritten. These are synthetic checks only.

Limitations that remain: The decision is a contextual heuristic, not a semantic proof. Does not rewrite, translate, or verify citations. Cannot see layout, colour or comments that are not represented in the extracted text. Not a substitute for an author's judgment on voice and disciplinary convention.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
