# Output contract — trend analysis

## Top-level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from input |
| `challenge_id` | string | `challenge-073af7d3` |
| `status` | enum | ok/partial/empty/error |
| `output_contract` | any | verbatim |
| `topic` | string | supplied or fallback |
| `corpus` | object | papers, years, year_min/max, early/late periods, normalization statement |
| `papers` | array | paper id/title/year/venue/method/citations/theme/themes_all/theme_basis |
| `themes` | array | theme counts, share, first/last year, early/late, status, paper ids |
| `theme_year_counts` | array | one row per year, total + one column per theme + share |
| `venues` | array | venue, papers, share |
| `methods` | array | method, papers, share, early_count, late_count, delta |
| `representatives` | array | theme, paper, criterion, selection_rule |
| `claims` | array | corpus-scoped claims |
| `counts` | object | papers, years, year_min/max, themes, unclassified, claims, representatives, methods, venues |
| `evidence` | array | `{claim, source, locator}` |
| `uncertainty` | array | unclassified, thin years, corpus scope |
| `missing` | array | absent fields |
| `sources` | array | input hashes |
| `change_records` | array | actions |
| `validation` | object | rewritten by validator |
| `contract_compliance` | object | mapped/unmapped |

## Theme row

```json
{
  "theme_id": "soil-carbon",
  "label": "Biochar and soil carbon",
  "papers": 6,
  "share": 0.5,
  "first_year": 2018,
  "last_year": 2024,
  "early_count": 3,
  "late_count": 3,
  "status": "stable",
  "paper_ids": ["P1", "..."],
  "keywords": ["biochar"]
}
```

Status vocabulary: `emerging`, `declining`, `growing`, `stable`, `absent`,
`unclassified`. Counts sum to the corpus; `unclassified` is a theme row only when
non-empty.

## Year row

```json
{"year": 2018, "total": 1, "soil-carbon": 1, "machine-learning": 0,
 "isotope": 0, "share_of_corpus": 0.083}
```

`total` equals the number of papers in that year and the sum of theme columns.
The sum of `total` equals the number of dated papers.

## Claim

```json
{
  "claim_id": "TC002",
  "text": "Theme 'Biochar and soil carbon' contains 6 of 12 corpus papers (50%); status=stable (early 3 vs late 3).",
  "metric": "theme_share",
  "value": {"papers": 6, "share": 0.5, "status": "stable"},
  "years": [2018, 2024],
  "paper_ids": ["P1", "P2", "P4", "P6", "P8", "P10"],
  "scope": "supplied corpus (12 papers, 2018-2025)",
  "field_wide": false,
  "kind": "corpus_trend",
  "confidence": 0.8,
  "confidence_basis": ["6 corpus papers assigned to this theme", "period split ..."]
}
```

Invariants:

1. `field_wide` is always false.
2. `scope` names the supplied corpus.
3. Every `paper_ids` id exists in `papers`.
4. `confidence` in [0,1] with a non-empty basis.
5. `kind` is `corpus_trend` or `corpus_gap`.
6. Text does not use field-wide overclaiming language.

## Representative row

```json
{
  "theme_id": "machine-learning",
  "paper_id": "P5",
  "year": 2022,
  "title": "...",
  "venue": "Environmental Data Science",
  "method": "ml_model",
  "citations": 18,
  "criterion": "earliest_in_theme + most_cited_in_theme",
  "selection_rule": "earliest + latest + most cited (if citations supplied); not citation-only"
}
```

Every non-empty theme has at least an earliest and a latest representative.

## Artifacts

`trends.md`, `themes.csv`, `theme_year_counts.csv`, `venues.csv`, `methods.csv`,
`representatives.csv`, `claims.csv`, `themes.json`.

## Contract aliases

`trends → claims`, `themes → themes`, `theme_year_counts → theme_year_counts`,
`venues → venues`, `methods → methods`, `representatives → representatives`.
Unknown keys get `null` + `unmapped`.
