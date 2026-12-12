# Expected result — synthetic federated-search example

> **SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.** Every record, DOI, PMID,
> author and venue in `mini_case.json` is invented to exercise the pipeline.
> The numbers below are the output of this package on that synthetic file; they
> are not a benchmark or an official result.

Command:

```bash
python scripts/run.py \
  --input examples/mini_case.json \
  --task examples/none.md \
  --out /tmp/federated_mini
python scripts/validate.py \
  --input examples/mini_case.json \
  --result /tmp/federated_mini/result.json
```

## Expected summary

| Item | Value |
|---|---|
| `status` | `partial` (two sources failed, one high-severity year conflict) |
| `counts.input_records` | 6 |
| `counts.unique_works` | 4 |
| `counts.duplicate_records_merged` | 2 |
| `counts.duplicate_groups` | 2 |
| `counts.sources_total` | 5 |
| `counts.sources_failed` | 2 |
| `counts.single_source_works` | 2 |

## Expected works

| Work | Record ids | Year | DOI | Why |
|---|---|---|---|---|
| `W0001` | `cr-1`, `pm-4` | 2024 | `10.1000/syn.2024.001` | Exact DOI match; PubMed title differs only by a final period and venue abbreviation |
| `W0002` | `cr-2` | 2023 | `10.1000/syn.2024.002` | Singleton (Crossref only) |
| `W0003` | `cr-3`, `oa-6` | 2023 | `10.1000/syn.2022.006` | Fuzzy title + same first author + one-year difference; year conflict is reported |
| `W0004` | `pm-5` | 2022 | `10.1000/syn.2022.005` | Singleton (PubMed only) |

## Expected source status

| Source | Status | Records | Notes |
|---|---|---:|---|
| `crossref` | `ok` | 3 | Supplies two single-source works |
| `pubmed` | `ok` | 2 | Shares a DOI with Crossref |
| `openalex` | `partial` | 1 | Response truncated; status retained |
| `arxiv` | `timeout` | 0 | **Must appear** in source status, failed sources and missing |
| `semantic_scholar` | `permission_denied` | 0 | **Must appear**; 403 is not an empty result |

## Expected conflicts

| Work | Field | Values (source) | Selected | Severity |
|---|---|---|---|---|
| `W0001` | `venue` | Journal of Synthetic Information Science (crossref) / J Synth Inf Sci (pubmed) | full Crossref venue | medium |
| `W0003` | `year` | 2023 (crossref) / 2022 (openalex) | 2023 | high, `needs_review` |

`abstract` differences are not conflicts: the longest abstract is selected and
both raw values remain in provenance.

## Expected coverage

`coverage_matrix.by_field.title.sources_with_field` contains
`crossref`, `pubmed`, `openalex`;
`sources_without_field` contains `arxiv`, `semantic_scholar`.
`coverage_ratio_all_sources = 0.6`, `coverage_ratio_active_sources = 1.0`.
The all-source ratio is the honest one: two databases were unavailable.

## Checks

- `validate.py` returns `ok: true`, 0 errors, 0 warnings.
- A second run produces the same work order, memberships and DOIs.
- A flat record list with `source` fields is grouped into `db_a` and `db_b`.
- An empty source list produces `status: empty`.
- A missing `case.json` produces `status: error` and no invented records.
- The `output_contract` object is echoed verbatim, and `notes` is filled from
  `summary`.
