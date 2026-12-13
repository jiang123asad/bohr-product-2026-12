# Literature screening and intelligent ranking

A self-contained Skill for screening a finite candidate-paper set against a
research question and producing a reviewable, deterministic shortlist. It is the
submission for `challenge-2dd1f64c` in the December 2026 Bohr Product challenge.

## Quick start

Requirements: Python 3.10+, standard library only. No network, no credentials.

```bash
python scripts/demo.py          # bundled synthetic case, one command
```

For a real case:

```bash
python scripts/screen.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare
# edit /app/output/judgment_template.json -> save as /app/work/judgments.json
python scripts/screen.py --input /input/case.json --task /input/task.md --out /app/output --judgments /app/work/judgments.json --stage finalize
python scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json
```

The 3-minute roadshow script is in `ROADSHOW.md`.

`screen.py` always writes a complete baseline result, even if the agent never
edits the judgment file. `prepare` never reads an existing judgments file. On
`finalize`, an untouched heuristic template remains `judged_by: heuristic` and
`status: partial`; after reviewing a row, replace its prefill note (and correct
any fields needed). Object-form judgment files must have the same top-level
`case_id` as the case. Damaged JSON or a case-id mismatch falls back honestly to
the heuristic with a partial result. The agent's judgments are what resolve
semantic cases that a keyword heuristic cannot: review versus primary study,
animal versus human, keyword-in-title but wrong object, preprint versus
published version.

## What it does

1. **Adapts to the case schema** — common candidate containers, field aliases,
   nested query objects, dict-of-records.
2. **Normalizes metadata** — DOI, arXiv id, PMID, title, authors, year, venue,
   publication type; missing values stay missing.
3. **Clusters versions conservatively** — same DOI/arXiv/PMID or near-identical
   title/author/year; title evidence does not override clearly conflicting years
   or different DOIs on ordinary records. The explicit preprint/published pair
   in the mini case remains supported. Published version is canonical; every
   duplicate row stays visible with `duplicate_of`, and transferred evidence
   names its donor `source_id`.
4. **Screens every record** — `keep` / `maybe` / `exclude`, `direct` / `indirect`
   / `irrelevant`, five facets, reason codes, verbatim evidence, confidence.
   Explicit `exclusion_criteria` and literal `exclusion_terms` affect the
   heuristic; confidence below 0.60 cannot produce `keep`. Missing titles are
   never backfilled from abstracts.
5. **Ranks deterministically** — label group first, then the weighted score, then
   year, title and id; ties are disclosed.
6. **Handles conflicts and gaps** — annotation disagreement, missing abstract or
   year, empty candidate set, missing input, unknown output-contract fields.
7. **Writes human-review artifacts** — `review.csv`, `review.md`, `worklist.md`,
   `judgment_template.json`, `validation.json`.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | the Skill entry point: triggers, workflow, rubric, failure handling |
| `scripts/screen.py` | deterministic engine |
| `scripts/demo.py` | one-command demo on the bundled synthetic case |
| `scripts/validate.py` | independent structural/provenance validator |
| `scripts/selftest.py` | synthetic end-to-end mini-case test |
| `scripts/regression_test.py` | focused regressions for judgment provenance, exclusions, versions, ties and missing titles |
| `ROADSHOW.md` | 3-minute product demo, judge questions and limits |
| `assets/synonyms.json` | bilingual synonym table for the heuristic only |
| `references/labeling-guide.md` | label definitions and boundary cases |
| `references/scoring.md` | formula, weights, ties, k |
| `references/conflict-rules.md` | duplicates, conflicts, missing metadata, empty/error |
| `references/output-contract.md` | field-by-field output schema |
| `references/schema-map.md` | accepted input aliases and container shapes |
| `examples/mini_case.json` | synthetic 5-record example |
| `examples/mini_judgments.json` | synthetic agent judgments |
| `examples/expected_mini_result.md` | expected example output, clearly marked |

## Self-check

```bash
python -B scripts/selftest.py
python -B scripts/regression_test.py
```

Expected output: `SELF-TEST PASS` and unittest `OK`. The mini test checks labels,
the duplicate merge, rank order, determinism, the heuristic-only fallback and
`validate.py`. The regression suite additionally proves that stale/unmodified
or malformed judgments cannot become false agent/ok results, explicit
exclusions and the 0.60 confidence gate work, review requests affect method
scoring, conflicting versions stay separate, transferred evidence is sourced,
non-adjacent ties share one group, and missing titles stay missing. Both test
scripts prevent child Python processes from writing bytecode caches.

## Scope and limits

- Finite candidate-set screening only; no live database search, no claim of
  global recall.
- Title/abstract screening only; no full-text eligibility.
- No citation counts or impact factors; they are not in the input.
- The score is a priority aid, not a probability that a paper is correct.
- The heuristic baseline is conservative; semantic judgments need the agent
  step. Without it, the result is `status: partial` and `judged_by: heuristic`.

## Maintenance

- Version: 1.1.0.
- To add an input alias, edit the tuples at the top of `scripts/screen.py` and
  update `references/schema-map.md`.
- To add a domain synonym, edit `assets/synonyms.json`; synonyms affect the
  heuristic only, never a hard criterion.
- To change weights, edit `WEIGHTS` in `scripts/screen.py` and update
  `references/scoring.md`; re-run `selftest.py`.
- Keep the package under 50 UTF-8 files, 500 KB each, 2 MB total, no symlinks.

## License

Text and code in this package are provided for the challenge submission. Add a
project-level license before public redistribution if required by the host
repository.
