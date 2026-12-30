# Failure modes

challenge-4ca18f1d

| # | Situation and behaviour |
|---|---|
| 1 | No term pair: `status: empty`; write empty artifacts; do not generate a glossary from general knowledge. |
| 2 | A CSV has no recognizable header: treat the first two non-empty columns as source and target only if they are non-empty; otherwise report the file as unreadable. |
| 3 | A source term appears with two targets in one domain: keep both, flag a conflict, and add a pending entry with all candidates. |
| 4 | A target is missing: keep the source row, mark it pending, and never call a machine-translation service. |
| 5 | A definition, usage boundary or evidence is missing: keep the attested pair, mark the status field `missing`, lower the evidence level when needed, and list the gap. |
| 6 | An `input.json` directory is passed: resolve `input.json` first, then `case.json`; do not report no input if either exists. |
| 7 | A source card has YAML frontmatter: skip frontmatter when extracting pairs or quotes; do not turn `source_id: S01` into a term pair. |
| 8 | A source card and `sources.json` describe the same source: link them by source id/card path and count the literature source once. |
| 9 | An explicit evidence quote is not found in a supplied card (for example a paraphrase or line-wrapped wording): set `quote_verified=false`, record `provided_unverified`, and ask for owner review. |
| 10 | No evidence record and no content sentence can be found: keep the term or pending row, write an evidence gap with `evidence_level=D`, and never use the source term itself as a quote. |
| 11 | A source card is missing, unread or access failed: record `missing` / `unread` / `access_failed` in `sources.json` and run-log; do not invent its content. |
| 12 | Two rows are duplicates only after normalization: merge on source + target + domain, record `rows_merged` and every merged locator; do not merge different domains. |
| 13 | A maintenance request has no deterministic rule: record it in `changes.json`, `maintenance_requests` and run-log with its status; do not silently apply or delete an entry. |
| 14 | An `output_contract` field is unknown: set it to `null`, list it in `contract_compliance.unmapped`; do not mutate the contract. |

## General rules

- Write a partial `result.json` before raising; never leave the output directory
  without a status.
- Distinguish `empty` (nothing to do) from `error` (input could not be read) and
  from `partial` (some work succeeded).
- A missing optional field is not an error; a missing required fact is recorded
  in `missing` or `pending.json`, not guessed.
- A conflict between two supplied sources is recorded in `uncertainty`; the
  script does not silently choose one.
- Permission failures, unreadable archives and missing engines are reported as
  software state, not as scientific findings.
- The Skill never makes a network call and never asks for a credential.
- The validator exits 1 on structural errors and prints a JSON report; a passing
  structure check is not a claim of academic correctness.
