# SUBMISSION

## 好任务

The Skill is for building a reusable bilingual glossary from material the author already trusts. The input is a case glossary, a table or explicit term records; the output is a normalized CSV/JSON database with provenance, a pending list for missing targets and a conflict list. It does not translate a manuscript, search the web or decide which of two attested targets is correct.

Why this is worth doing: A term database is only useful if every entry can be traced back to a source and if unresolved terms are visible. Silently inventing a translation or choosing one of two attested targets creates exactly the kind of error that is hard to detect later.

## 好作品

`SKILL.md` defines the attested-pair rule and the output schema. `scripts/run.py` parses explicit records, CSV/TSV, Markdown tables, JSON and inline pairs, then normalizes, merges, flags conflicts, assigns ids and writes all tables. `scripts/validate.py` independently checks that every target is attested in the input, that duplicate keys are merged and that pending terms are covered. `scripts/selftest.py` runs the synthetic case, a glossary-only case, an empty case and missing input.

The entry point is `SKILL.md`; the runtime contract is in
`references/output-contract.md`; the decision rules are in
`references/method.md`; failure behaviour is in `references/failure-modes.md`.

## 好效果

On the synthetic case, `selftest.py` prints `SELF-TEST PASS`: 13 input rows become 9 term rows after 4 duplicate merges, with 1 conflict group and 1 missing target. The conflict keeps both 膜污染 and 膜结垢, `alginate` stays pending with no target, and the validator confirms every target appears in the input. The glossary-only case parses three terms without explicit JSON records. These are synthetic checks only.

Limitations that remain: Does not search the web, read paywalled papers or verify a term against an external standard. Does not machine-translate or infer a target from context. Cannot resolve a genuine terminological conflict; it presents the candidates for an author or domain expert. Inline extraction is conservative and may miss pairs written in free prose without a delimiter.

No official score, benchmark gain or human review is claimed. The only evidence
reported here is the synthetic self-test that ships with the package.
