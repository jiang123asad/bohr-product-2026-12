# SUBMISSION

## 好任务

This Skill is for building and maintaining a reusable bilingual terminology
database when the author already has material to trust: an existing library to
audit (C01), a domain brief with literature source cards to build a new table
(C02), or an old table with change requests to maintain (C03). Typical input is
`input.json` or `case.json`, `task.md`, `sources.json`, `source-cards/`, optional
`existing-library.json`, `evidence.json` and `change-requests.json`. The expected
output is a normalized bilingual table (`terms.json` / `terms.csv`), a pending
table for missing targets and conflicts, source metadata, per-term evidence with
quotes and locators, a change record, a run log and a summary.

It does not machine-translate, infer a target from a parallel sentence, search
the web, read paywalled papers, resolve a genuine terminology conflict, or turn
maintenance requests into speculative edits. Why this is worth doing: a term
database is useful only when every entry and every quote can be traced back to a
specific source position, and when unresolved evidence stays visible. Silently
inventing a translation or a citation creates an error that is expensive to
detect later.

## 好作品

`SKILL.md` defines the attested-pair rule, evidence levels, abbreviation rule and
output schema. `scripts/run.py` is the deterministic entry point: it resolves
`input.json` / `case.json` or a case directory, parses nested term lists,
dict-of-dicts glossaries, CSV/TSV, Markdown tables, inline and bilingual
parenthetical pairs, merges duplicates, flags conflicts, and preserves a baseline
before any optional agent pass. `scripts/provenance.py` reads source metadata and
source cards, prevents double counting, links explicit evidence, searches supplied
content for an exact quote and locator, checks `quote_verified`, and links an
abbreviation only when the full form and abbreviation co-occur. It never invents
a quote, source ID or target.

`scripts/validate.py` independently re-reads the input, result and companion
files: it checks `output_contract` fields, stable IDs, required term fields,
attestation, duplicate keys, conflict coverage, evidence-ID resolution, verified
quote presence, abbreviation attestation, stats, coverage, CSV/JSON mirrors and
input hashes. `scripts/selftest.py` runs the original synthetic case and a second
synthetic `input.json` + source-card case. The runtime contract is in
`references/output-contract.md`; decision rules are in `references/method.md`;
failure behaviour is in `references/failure-modes.md`.

## 好效果

All checks shipped with the package were run locally on synthetic data:

- `examples/mini_case.json` + `examples/glossary.md`: 13 input rows become 9 term
  rows after 4 duplicate merges, with 1 conflict group (`膜污染` / `膜结垢`),
  1 missing target (`alginate`) and 1 missing definition. `validate.py` exits 0.
- `examples/provenance_case/`: 6 input rows become 4 terms after 2 merges; 2
  source records cover 2 source cards without double counting; 2 abbreviations
  (`HRT`, `TMP`) are paired with their attested full forms; 1 term remains
  pending; all 4 terms carry a verified source quote. `validate.py` exits 0.
- Document-only, empty-input and missing-input paths are exercised: the glossary
  table parses without explicit records, empty input returns `status: empty`, and
  missing input returns `status: error` without fabricating content.
- `python scripts/selftest.py` prints `SELF-TEST PASS`.

Limitations that remain: offline only; no web search or paywalled retrieval; no
machine translation; genuine terminology conflicts are presented rather than
resolved; abbreviation and inline extraction are heuristic and may miss
non-standard forms; exact quote verification normalizes whitespace only and does
not treat a paraphrase as verified. Maintenance requests are preserved and
reported, not auto-applied when no deterministic rule and evidence exist. No
official score, benchmark gain or human review is claimed; the only evidence
reported here is the synthetic test suite that ships with the package.
