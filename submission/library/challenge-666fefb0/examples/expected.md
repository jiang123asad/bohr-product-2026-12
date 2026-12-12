# Synthetic expected result — NOT A FORMAL CASE ANSWER

`examples/mini_case.json` and `examples/fixtures/files/` are invented for
pipeline testing. People, journals and DOIs are synthetic.

## Expected

- `status: partial`
- 10 records
- 1 duplicate group: `{R001, R002, R003, R010}`, canonical `R001`
- `R002` role `preprint_version`; `R010` role `exact_duplicate`;
  `R003` role `duplicate`
- 10 unique proposed names
- `R005` → `undated_anon_untitled.csv`
- `R006` → a name containing `陈林`
- `R004` type `review`, primary topic `reviews`
- `R001` topics include both `machine-learning` and `soil-carbon`
- `unresolved_items`: `R005` (missing title), `R006` (unknown type)
- contract `reviewer_notes` preserved but unmapped

## Why these choices

- `R001` is the published version (DOI + venue); `R002` is its arXiv preprint;
  `R003` shares the DOI; `R010` shares the exact synthetic SHA-256. The canonical
  score prefers published, then metadata completeness, then input order.
- `R005` has only a path to a CSV, so it is a dataset with no title/year/author.
  The name uses all three fallbacks rather than inventing metadata.
- `R006` has a Chinese title and author; the classifier has soil-carbon keywords
  for `土壤`/`呼吸`/`碳`, but no type cue, so the type is `unknown` and the run is
  partial.

## Not covered

No real DOI resolution, no PDF fixture, no claim about a real library or a
baseline-agent comparison. Those require the platform's fixed cases.
