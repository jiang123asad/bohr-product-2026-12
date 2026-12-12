# SUBMISSION

## 好任务

The Skill is for multi-turn writing sessions where the same assistant is asked to clean, translate, quote and judge in succession. The input is the current request plus visible history and attachments; the output is a routing decision with action, object, version, scope, reasons and boundaries. It does not edit, translate or draft; it hands an authorized target to the appropriate downstream Skill.

Why this is worth doing: Continuing to clean when the next turn asks for a faithful translation can delete a negation; editing a reviewer's comment can break the response letter. A explicit routing decision is cheaper and safer than trying to infer the task while editing.

## 好作品

`SKILL.md` defines the action/object/version/scope model and the boundary codes. `scripts/run.py` classifies actions, detects mixed requests, extracts scope and version, applies the decision table, writes the routing table and performs the authorized action when target text is supplied. `scripts/validate.py` checks turn coverage, decision vocabulary, trigger consistency and the no-edit invariant. `scripts/selftest.py` runs the twelve-turn synthetic case, a single request, empty requests and missing input.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic twelve-turn case, `selftest.py` prints `SELF-TEST PASS`: 12 turns produce 13 sub-decisions, with 4 triggers, 7 no-trigger decisions, 2 clarifications and 1 split. The split keeps the reviewer quote as no_trigger, and no edited manuscript or diff is emitted. These are synthetic checks only.

Limitations that remain: Cannot machine-translate without a supplied translation text; a trigger with no target text is routed but not executed. Cue-based classification can miss indirect or highly colloquial requests; those become clarify rather than a guess. Cannot see attachments that were not provided or read comments stored outside the extracted text. Does not verify the scientific necessity of a limitation; it protects the category.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
