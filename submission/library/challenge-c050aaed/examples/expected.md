# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json`, `examples/fixtures/papers/` and
`examples/fixtures/annotations.csv` are invented for pipeline testing.

## Expected

- 10 annotations parsed; 2 duplicate groups
- `AG001`: `A001` (paper1) + `A002` (paper1_copy, same SHA-256, page 2,
  highlight, same quote) — canonical `A001`
- `AG002`: `A006` + `A007` (same page 4, margin note, identical note text) —
  canonical `A006`
- `A001.tags = ["soil-carbon", "machine-learning"]`
- `A006.tags` includes `statistics` (from `统计`)
- `A008.page = null`, `flags = ["page_missing"]`
- `A009` remains `paper1_v2`, page 2, not merged with `A001`
- `A003` (highlight) and `A004` (margin note) are not merged despite the same
  quote

## Queries

| Query | Mode | Expected hits |
|---|---|---|
| Q1 `ML` | tag | A001, A003 |
| Q2 `random forest` | text | A003, A004 |
| Q3 `machine learning` | concept | A001, A003 |
| Q4 `nonexistent-tag` | tag | `no_match` |
| Q5 `sample size`, page 4, paper1 | text | A005, A006 |

## Global

`status: partial` because A008 has no page and Q4 is a no-match; every hit keeps
the annotation's real page and locator; `reviewer_notes` is preserved in the
contract and reported as unmapped.

## Not covered

No raw PDF annotation extraction, no real Zotero account, no official score, no
baseline comparison. Those belong to the platform's fixed cases.
