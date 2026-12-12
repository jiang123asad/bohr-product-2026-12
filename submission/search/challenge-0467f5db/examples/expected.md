# Expected result — synthetic coverage/omission example

> **SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.** All references, DOIs,
> PMIDs, venues and records in `mini_case.json` are invented. The numbers below
> are this package's output on that synthetic file, not an official result.

Command:

```bash
python scripts/run.py \
  --input examples/mini_case.json \
  --task examples/none.md \
  --out /tmp/coverage_mini
python scripts/validate.py \
  --input examples/mini_case.json \
  --result /tmp/coverage_mini/result.json
```

## Expected summary

| Item | Value |
|---|---|
| `status` | `partial` (Scopus timeout) |
| `reference_set.total_raw` | 9 |
| `reference_set.unique` | 8 |
| `reference_set.duplicates` | 1 (`r1dup` → `r1`) |
| `reference_set.ineligible` | 1 (`r8`, retracted) |
| `reference_set.eligible` | 7 |
| `reference_set.matchable` | 7 |
| `coverage.baseline_numerator` | 3 |
| `coverage.numerator` | 7 |
| `coverage.denominator_matchable` | 7 |
| `coverage.baseline_coverage_matchable` | 0.4286 |
| `coverage.coverage_matchable` | 1.0 |
| `coverage.absolute_gain` | 0.5714 |

The denominator is 7 before and after supplemental search. Removing the
retrieval log changes the numerator to 0 but leaves the denominator at 7.

## Expected baseline coverage (3/7)

| Reference | Match method | Evidence |
|---|---|---|
| `r1` | `exact_doi` | DOI `10.1000/cov.001` |
| `r2` | `exact_doi` | DOI `10.1000/cov.002` (PMID also present) |
| `r3` | `title_author_year_exact` | title + Lena Fischer + 2018 |

## Expected miss categories (4 baseline misses)

| Reference | Category | Query | Field | Source / window | Evidence |
|---|---|---|---|---|---|
| `r4` | `query_term_gap` | `q3` | title | crossref / 2015–2026 | best query covers 20% of title terms; missing moisture, ingress, photovoltaic, module |
| `r5` | `time_window_gap` | `q4` | title,abstract | crossref / 2015–2026 | year 2010 is outside the query window |
| `r6` | `source_gap` | `q4` | title,abstract | embase / 2015–2026 | embase was not searched |
| `r7` | `field_restriction` | `q3` | title | crossref / 2015–2026 | query term “encapsulation” occurs in the abstract but not the title |

`r4`–`r7` are kept in `miss_analysis` even after supplemental search resolves
them, with `resolved_by_supplemental=true` and `resolved_by_query_id` set.

## Expected supplemental log

| Query | Round | New hits | Cumulative |
|---|---:|---:|---:|
| `sq1` (moisture ingress) | 1 | 1 (`r4`) | 4 |
| `sq2` (perovskite, 2008–2012) | 1 | 1 (`r5`) | 5 |
| `sq3` (embase) | 1 | 1 (`r6`) | 6 |
| `sq4` (abstract: encapsulation) | 2 | 1 (`r7`) | 7 |
| `sq5` (duplicate of sq1) | 3 | 0 | 7 |

Per-round gains: `[3, 1, 0]`. Stop rule: `no_new_hits` at round 3.
Coverage before `0.4286`, after `1.0`, absolute gain `+0.5714`, relative gain
`1.0`. `denominator_fixed=true`, `denominator=7`.

## Other checks

- `validate.py`: `ok: true`, 0 errors, 0 warnings.
- Two runs produce identical reference statuses, methods and categories.
- No retrieval log: denominator stays 7, numerator 0, coverage 0.0, no marginal
  gain claimed.
- No supplemental queries: 3 hits, 4 misses, `performed=false`,
  `marginal_gain=null`.
- Empty reference set: `status: empty`.
- Missing case: `status: error`.
- `output_contract` echoed verbatim; `notes` filled from `summary`.
