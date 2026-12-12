# SUBMISSION

## 好任务

The Skill is for the blank-page moment before a discussion exists. The input is a set of research records, an outline and a word range; the output is a complete discussion body plus a separate claim map and lint report. It explicitly does not edit a finished manuscript, judge whether a request should trigger editing, or supply literature the author did not provide.

Why this is worth doing: Most defensive prose is introduced during drafting, not during polishing. Deciding what kind of statement each record supports before writing prevents the two common failures: turning an open question into a defect and weakening a supported finding with an unsourced caveat.

## 好作品

`SKILL.md` defines the record statuses and the drafting contract. `scripts/defensive.py` holds the shared taxonomy and linter. `scripts/run.py` collects records, assigns roles, lints before entry, composes the sections, builds the claim map and evaluates D1-D8. `scripts/validate.py` re-reads the records and checks coverage, unsupported numbers and checklist consistency. `scripts/selftest.py` runs the synthetic case, an unsourced agent draft, empty records and missing input.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic seven-record case, `selftest.py` prints `SELF-TEST PASS`: five claims enter the draft, three items are suppressed (two unverified, one unsourced caveat), all eight checklist items pass and the clean body is 72 words. The unsourced agent-draft case becomes `partial` with a failed D1/D4, and the empty case returns `status: empty`. These are synthetic checks only.

Limitations that remain: Does not invent transitions, interpretations or limitations that the records do not contain. The prose can be stitched from record sentences and may need author smoothing; the Skill prioritizes traceability over fluency. Does not search the literature or verify whether a stated limitation is complete. The linter is lexical; subtle hedges that use field-specific phrasing may be missed and are left in place.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
