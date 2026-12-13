# SUBMISSION

## 好任务

The Skill is for the blank-page moment before a discussion exists. The input is a set of research records, an outline and a word range; the output is a complete discussion body plus a separate claim map and lint report. It explicitly does not edit a finished manuscript, judge whether a request should trigger editing, or supply literature the author did not provide.

Why this is worth doing: Most defensive prose is introduced during drafting, not during polishing. Deciding what kind of statement each record supports before writing prevents the two common failures: turning an open question into a defect and weakening a supported finding with an unsourced caveat.

## 好作品

`SKILL.md` defines the record statuses and the drafting contract. `scripts/defensive.py` holds the shared taxonomy and transactional pre-entry linter. `scripts/run.py` collects records, assigns roles, excludes unverified material from evidence, applies direct-source exceptions for declared limitations/future recommendations, composes localized sections, builds claim/evidence maps and evaluates D1-D8. Optional agent drafts are admitted atomically only after structure, source and lint checks; rejected candidates leave the safe baseline intact. `scripts/validate.py` independently re-reads records and checks evidence quotes, coverage, unsupported numbers, residual blocking lint and checklist consistency. `scripts/selftest.py` covers English and Chinese cases, accepted/rejected agent drafts, numeric preservation, empty records and missing input.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

The public [proselint](https://github.com/amperser/proselint) and [write-good](https://github.com/btford/write-good) repositories informed the named-rule/span diagnostics and explicit exception design. They are software references only, not scientific authorities and not runtime dependencies.

## 好效果

On the synthetic seven-record case, `python -B scripts/selftest.py` prints `SELF-TEST PASS`: five claims and five direct evidence rows enter the result, three items are suppressed (two unverified, one unsourced caveat), all eight checklist items pass and the clean body is 72 words. A structure-preserving supported agent pass is accepted; an unsourced agent candidate is rejected before entry and the safe baseline remains clean with `status: partial`. Additional synthetic checks verify that mixed-clause cleanup retains a 38% finding, numeric caveats are preserved for review rather than erased, Chinese necessary caution and named future work survive, generic/unverified Chinese text is blocked, and empty/error result shells validate. These are synthetic checks only.

Limitations that remain: Does not invent transitions, interpretations or limitations that the records do not contain. The prose can be stitched from record sentences and may need author smoothing; the Skill prioritizes traceability over fluency. Does not search the literature or verify whether a stated limitation is complete. The linter is lexical; subtle hedges that use field-specific phrasing may be missed and are left in place.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
