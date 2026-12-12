# Method — corpus frontier and trend analysis

## 1. Unit and scope

- Unit: one supplied paper record.
- Corpus: all records in `case.papers` (aliases accepted).
- Denominator: the corpus size for every share.
- No external denominator, citation index, or live search is available.
- Every claim carries `scope: "supplied corpus (N papers, YYYY-YYYY)"` and
  `field_wide: false`.

## 2. Theme construction

### Supplied themes

A theme is `{id, label, keywords[]}`. A string theme becomes
`{id: slugify(string), label: string, keywords: [string]}`.

### Derived themes

When no themes are supplied:

1. Tokenise title + abstract + keywords.
2. Drop stopwords, tokens <= 3 chars and pure digits.
3. Document frequency per token.
4. Take up to six tokens with df >= 2, ordered by df descending then token.
5. Each token is a theme with that single keyword.

This fallback is deterministic but shallow; the result is flagged in `themes.json`
(`derived: true` when implemented) and theme quality is a documented limitation.

## 3. Assignment

Explicit theme wins if the paper's `theme`/`themes` matches a theme id or label
after normalisation. Otherwise:

```
score(theme) = 2 * count(keyword in title)
             + 1 * count(keyword in abstract + keywords)
```

Highest score wins; tie → earlier theme in the supplied order. Score 0 →
`unclassified`.

`themes_all` stores all themes tied at the top score. Primary assignment is used
for counts so each paper contributes exactly once.

## 4. Periods

```
lo = min(year), hi = max(year)
mid = lo + (hi - lo) // 2
early = (lo, mid)
late  = (mid + 1, hi)
```

Examples: 2018–2025 → early 2018–2021, late 2022–2025. 2020–2021 → early 2020,
late 2021. Single year → both periods are that year; trend status is `partial`.

## 5. Status

```
if no papers: absent
elif early == 0 and late > 0: emerging
elif early > 0 and late == 0: declining
elif late < 0.5 * early: declining
elif late > 1.5 * early: growing
else: stable
```

No significance test, no regression, no change-point detection. The rule is
transparent and recomputable by the validator.

## 6. Venue and method

- Venue: exact string from the record; missing → `not_reported`.
- Method: lower-case, spaces → underscores; missing → `not_reported`.
- Method shift row: `early_count`, `late_count`, `delta = late - early`.
- The shift claim uses the largest absolute delta; ties resolved by method name.

## 7. Representatives

Per theme:

1. earliest by `(year, paper_id)`;
2. latest by `(-year, paper_id)`;
3. most cited among records with numeric `citations`, by
   `(-citations, paper_id)`, if any.

A paper may satisfy more than one criterion; criteria are joined with ` + `.
`selection_rule` is stored on every row. The rule is not citation-only.

## 8. Claims and confidence

| Metric | Confidence | Basis |
|---|---|---|
| corpus_size | 0.95 | direct count |
| theme_share (>=3 papers) | 0.80 | theme count + period split |
| theme_share (1–2 papers) | 0.55 | thin theme |
| method_shift (>=4 papers) | 0.75 | method labels + period split |
| method_shift (<4 papers) | 0.60 | thin method group |
| corpus_gap | 0.55 | absence in corpus only |

All are heuristic. They are not p-values or probabilities of a field trend.

## 9. Gap signals

Generated for declining themes and themes with <= 1 paper. The text must include
"gap in the supplied corpus, not evidence that the topic is absent from the
field." Validator checks the claim kind and scope.

## 10. Determinism

Paper order follows input. Theme rows follow the supplied theme order, then
`unclassified`. Year rows are ascending. Venue/method rows sort by count desc then
name. Representatives sort by theme, criterion order, paper id. Claim ids are
sequential. Only `change_records[].at` varies.
