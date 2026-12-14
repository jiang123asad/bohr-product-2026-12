# Search coverage and omission analysis Skill

`challenge-0467f5db` — 检索覆盖率与遗漏分析 / Search Coverage and Omission Analysis.

Measures how much of a **frozen known-reference set** the supplied retrieval log
actually found, lists every missed reference, attributes each baseline miss to a
specific query, field, source or time window, and measures supplemental-search
marginal gain against the same denominator.

## Quick start

```bash
python scripts/demo.py          # bundled synthetic case, one command
```

For a real case:

```bash
python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python scripts/validate.py --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
python scripts/selftest.py
```

The 3-minute roadshow script is in `ROADSHOW.md`.

Synthetic example:

```bash
python scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/coverage_mini
python scripts/validate.py --input examples/mini_case.json --result /tmp/coverage_mini/result.json
```

## Outputs

| File | Content |
|---|---|
| `result.json` | reference set, coverage arithmetic, per-reference status, miss analysis, supplemental gain, evidence, uncertainty, contract echo |
| `coverage_matrix.csv` | one row per reference with status, method, matched ids, miss category |
| `misses.md` | coverage statement, category table, miss table with query/field/source/window, supplemental table, limits |
| `validation.json` | independent validator report (optional `--report`) |

## Core guarantees

- **Denominator from the reference set only.** `denominator_origin` names the
  frozen set and `denominator_retrieval_dependent` is `false`.
- **Three denominators visible.** `matchable` (primary), `eligible`
  (unmatchable counted as missed), `total` (ineligible included). None is hidden.
- **Eligible omissions stay visible.** Legacy `missed`/`baseline_missed` remain
  matchable-only; `eligible_missed`/`baseline_eligible_missed` additionally include
  every unmatchable eligible reference. `miss_analysis` covers all eligible omissions.
- **Non-destructive duplicate merge.** Complementary fields and authors are merged,
  with `merged_from`, `metadata_variants` and source provenance; non-empty
  representative values are not overwritten.
- **Conflict-safe match ladder.** Persistent-ID equality remains a hit even when
  weak metadata conflicts; the conflict is exposed as `metadata_conflicts` and
  `needs_review`. Title-only matching still excludes DOI/PMID/arXiv/author/year
  conflicts, then uses title+author+year exact → fuzzy ≥0.92 → title-only review.
- **Miss attribution.** `time_window_gap`, `source_unavailable`, `source_gap`,
  `field_restriction`, `query_term_gap`, `title_variant`, `identifier_gap`,
  `not_retrieved_unknown`; each with a query/field/source/window locator where
  attributable.
- **Baseline misses preserved.** Supplemental search does not erase the initial
  omission profile; resolved misses keep their category and gain
  `resolved_by_supplemental`.
- **Honest marginal gain.** Same denominator before/after; a query with zero new
  references is not an improvement; no supplemental log means
  `marginal_gain=null`. `coverage_at_stop` is separate from the full-log
  `coverage_after`; failed rounds cannot stop as saturation, and zero/low gain
  only meets a stopping rule rather than proving exhaustive saturation. Empty
  denominators are null rather than errors.

## Dependencies

- Python 3.10+.
- Standard library only (`argparse`, `csv`, `difflib`, `hashlib`, `json`, `re`,
  `unicodedata`, `pathlib`, `datetime`).
- No network, no credentials, no third-party packages.

## What it does not do

- It does not search databases; it analyses the supplied retrieval log.
- It does not estimate global recall; coverage is relative to the reference set.
- It does not prove that a different query would have found a missed paper.
- It does not read full texts or perform formal eligibility screening.
- It does not match translated titles semantically.

## Input variability

Reference sets can be lists (including nested bare title strings), dicts with
`references`/`records`/`items`/`studies`, dicts keyed by id, or
`review.references`. Retrieval can be source blocks with nested `queries`, query
blocks with `records`, Crossref `response.message.items`, EuropePMC
`resultList.result`, flat `retrieved_records`, or a dict keyed by record id.
Nonempty opaque responses become `unparsed`/`partial`, never valid zero-result
queries. Explicit `success:false`/`ok:false` is honoured. Queries with zero
records are retained for attribution. Supplemental queries can be top-level or
nested in rounds; `round` is honoured.

## Tests

`scripts/selftest.py` covers 9 raw references → 8 unique, 1 retracted, 7
matchable; 3/7 baseline coverage; four distinct miss categories; five
supplemental queries in three rounds (gains 3, 1, 0; stop on zero); API
envelopes, unparsed/failed responses, cross-query id uniqueness, match conflicts,
retraction-preserving and metadata-merging dedup, eligible-unmatchable omissions,
explicit `records`/`match` contract aliases and declared JSON types, source
attribution without query text, stop/full-log semantics, failed rounds and empty
denominators. Raw-input validator regressions reject injected records, unrelated
real-record matches, wrong contract types and dropped unmatchable omissions. It
also verifies that the validator rejects a wrong coverage ratio and empty
`matched_record_ids`, plus no-retrieval/no-supplemental behavior, determinism,
empty and missing input.
Current status: `SELF-TEST PASS`. Version 1.2.1 adds legacy/eligible omission
compatibility, exact-ID metadata-conflict review, phase-isolated baseline source
status, JSON-Schema required-field handling, and explicit non-saturation semantics.

## Maintenance

- Bump `VERSION` on rule changes.
- Keep `references/method.md` and `references/output-contract.md` normative.
- Run `selftest.py` before submission.
- The package is self-contained and imports nothing from other challenges.
- Never add credentials or live endpoints.
