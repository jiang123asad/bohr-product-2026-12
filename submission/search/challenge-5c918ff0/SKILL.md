---
name: federated-search-merge
description: Merge responses from several bibliographic databases into one non-redundant record set with exact/fuzzy duplicate decisions, field-level provenance (source database, source field, raw value, request and query), configurable conflict resolution, per-source failure status and a field coverage matrix. Use when a task supplies multi-database search responses, per-database JSON/CSV exports, or a flat record list tagged by database and asks for 多数据库联合检索, 跨库去重, 字段归一, 结果合并, 来源回溯, coverage comparison, or a single auditable candidate set. Do not use it to call live databases or screen full texts.
---

# Federated search: merge, deduplicate, and keep provenance

This Skill turns several structurally different database responses into one
record set that a reviewer can audit. It answers three questions that a naive
"concatenate every response" pipeline cannot answer:

1. How many **distinct works** are in the union, and why was each pair merged?
2. For every merged field, **which database and which raw field** supplied the
   selected value, and what did the other databases say?
3. Which databases or fields are **missing**, including databases that failed,
   so that silence is never presented as absence?

It never calls a live API, never invents metadata, and never hides a failed
source.

## When to use

Use when the input contains at least one of:

- a `databases`, `sources`, `responses`, `results_by_source` or `providers`
  container, where each entry has a database name and a list of records;
- a flat record list in which every record carries a `source`, `database` or
  `provider` field;
- several per-database JSON exports that the caller has placed in one case file.

Typical requests: “merge these Crossref/PubMed/OpenAlex results”, “deduplicate
this multi-database export”, “which fields came from which database”, “which
database timed out”, “how many unique papers did we actually find”, “show me a
coverage matrix”, “explain every duplicate decision”.

Do **not** use for:

- live querying, pagination, rate-limit handling against a real API;
- relevance screening or inclusion/exclusion decisions (a separate Skill);
- full-text reading, meta-analysis, or writing a review;
- patent families (use the patent Skill; patent numbers and legal status have
  different semantics).

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | case id, research question, per-database response blocks or flat records, optional query log, optional `source_priority`, optional `output_contract` |
| `/input/task.md` | no | task instructions; read, hashed, and summarised into `task_brief`; never used to invent records |

Schema variability handled by the script:

- **Source containers**: `databases`, `sources`, `responses`,
  `database_responses`, `results_by_source`, `federated_results`,
  `search_results`, `providers`, `source_responses`, `source_results`,
  `db_results`, `search_responses`, `query_results`, `queries`.
- **Container shapes**: list of blocks; dict keyed by database name; a single
  block with `records`; nested `response.results`; dict keyed by record id;
  a flat record list tagged with `source`.
- **Record fields**: `title`/`article_title`/`paper_title`,
  `abstract`/`summary`, `authors`/`author`/`creator`/`authorString`,
  `year`/`publication_year`/`issued`/`publication_date`,
  `doi`/`DOI`, `pmid`/`pubmed_id`, `arxiv_id`/`eprint`,
  `venue`/`journal`/`container_title`, `type`/`publication_type`, `url`.
  Identifiers may also sit under `ids` / `identifiers` / `external_ids`.
- **Source status**: `status`, `state`, `outcome`, `ok`/`success`, `error`.
  Unknown status with records becomes `ok`; unknown status without records
  becomes `empty`, not `ok`.
- **Query provenance**: block-level `query`/`query_id`/`request`, overridden by
  record-level `query`/`query_id` when present.

Missing values stay `null` or `""`. They are never backfilled from memory or
from another database that did not supply the field.

## Outputs

All outputs are written under `/app/output`:

| File | Purpose |
|---|---|
| `result.json` | complete machine-readable result: merged works, per-field provenance, duplicate decisions, near misses, source status, coverage matrix, conflicts, missing data, evidence, uncertainty, contract echo |
| `merged_records.csv` | one row per unique work for human review |
| `coverage_matrix.csv` | source × field presence matrix, including failed sources |
| `review.md` | source status, field coverage, conflicts and limits |
| `validation.json` | independent report written by `validate.py` when `--report` is used |

`result.json` top-level keys include `case_id`, `challenge_id`, `status`,
`output_contract`, `summary`, `counts`, `source_status`, `merged_records`,
`duplicates`, `dedup_decisions`, `near_miss_pairs`, `field_provenance`,
`coverage_matrix`, `conflicts`, `missing`, `evidence`, `uncertainty`, `sources`,
`artifacts`, `change_records` and `validation`.

## Workflow

The evaluator installs the package as `/skills/weekly-skill`. Substitute the
actual install path if different.

```bash
# Installed path: /skills/weekly-skill
# The commands below use the installed path directly.
```

### 1. Merge and produce a complete baseline

```bash
python "/skills/weekly-skill/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output
```

This writes `result.json` plus the three review artifacts in one deterministic
pass. It is the only mandatory command. It always writes a complete result, even
when some sources fail, so a usable deliverable exists early.

### 2. Inspect the audit surface (agent step, no rewriting required)

Read `/app/output/review.md` and, if needed, `/app/output/result.json`. Check:

1. `source_status` lists **every** database, including zero-record and failed
   ones; an `error`, `timeout`, `rate_limited` or `permission_denied` row must be
   mentioned in `uncertainty` and `missing`.
2. `duplicates[*].reason` and `dedup_decisions[*].signals` explain every merge.
3. `near_miss_pairs` lists high-similarity pairs that were **not** merged.
4. `conflicts` lists every field with more than one distinct value and names the
   selected value and its source.
5. `coverage_matrix.by_field[*].sources_without_field` names the sources that
   never supplied each key field.

If the agent adds a manual decision (for example “these two records are the same
work despite the year mismatch”), record it in `/app/work/review_notes.json` and
mention it in the final answer. Do not edit `result.json` in place without
recording a `change_records` entry; the validator will still check the original
inputs.

### 3. Validate independently

```bash
python "/skills/weekly-skill/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit code 0 means no structural errors. Errors mean a real structural problem:
missing input coverage, unknown record ids, a source without a status row, a
failed source reported as `ok`, a counts mismatch, an untraceable DOI, a
contract that was not echoed, or a missing/mismatched artifact hash. Fix the
cause; do not delete the failing row.

### 4. Self-test (before submission, not part of a formal case)

```bash
python "/skills/weekly-skill/scripts/selftest.py"
```

Uses `examples/mini_case.json`, which is synthetic. Prints `SELF-TEST PASS` and
does not touch `/app/output`.

## Method and rubric

### 1. Source discovery and status

Every source block becomes one `source_status` row. Status vocabulary:

| Status | Meaning in the output |
|---|---|
| `ok` | response parsed and contains records |
| `empty` | response parsed, zero records; this is a real zero, not a failure |
| `partial` | response declares partial/truncated |
| `timeout` | timeout / timed out |
| `rate_limited` | 429 / throttled |
| `permission_denied` | 401/403/auth failure |
| `error` | any other failure, including `ok: false` and parse exceptions |

The raw status string is kept in `status_raw`. A failure is **never** converted
to an empty result: it stays in `source_status`, `coverage_matrix.failed_sources`,
`missing`, and `uncertainty`. Overall `status` is `partial` whenever a source is
not `ok`/`empty`, even if other sources returned records.

### 2. Field normalisation

| Field | Normalisation | Missing vs unknown |
|---|---|---|
| `title` | HTML stripped, whitespace collapsed, NFKC for the comparison key; the display title keeps original case | absent on every record → `null`/`""`, `field_status=missing` |
| `authors` | string split on `;` / ` and ` / list of names or `{given, family}` objects | empty list, listed in `missing` |
| `year` | first 1800–2100 year found | `null`; never inferred from another record |
| `doi` | lowercase, `https://doi.org/` and `doi:` prefixes removed, URL-decoded | `""` |
| `pmid` | digits only | `""` |
| `arxiv_id` | prefix and `vN` suffix removed | `""` |
| `venue` | whitespace collapsed; compared case/punctuation-insensitively | `""` |
| `publication_type` | controlled vocabulary: `journal_article`, `review`, `systematic_review`, `rct`, `preprint`, `conference_paper`, `book`, `book_chapter`, `dataset`, `thesis`, `editorial`, `other`, `unknown` | `unknown` |

The distinction that matters: **missing** means the supplied records do not
contain the field; **unknown** means the record explicitly carries an
unrecognised value (e.g. a type string outside the vocabulary). Neither is
silently replaced with a plausible value.

### 3. Duplicate decisions

Two records are the same work when one of these holds, in order:

| Rule | Condition | Confidence |
|---|---|---|
| `exact_doi` | normalised DOIs equal and non-empty | 0.995 |
| `exact_pmid` | PMIDs equal and non-empty | 0.99 |
| `exact_arxiv` | arXiv ids equal and non-empty | 0.99 |
| `fuzzy_title_author_year` | title similarity ≥ 0.92, same first-author last name, year difference ≤ 2 (or one year missing) | 0.80–0.97 |
| `fuzzy_title_author` | title similarity ≥ 0.97 and first author equal or last-name Jaccard ≥ 0.34 | 0.78–0.95 |
| `fuzzy_title_year_missing_author` | title similarity ≥ 0.995, same year, author list missing on one side | 0.70, `needs_review=true` |

Title similarity is `max(SequenceMatcher ratio, token Jaccard)` on the normalised
title, so word order changes and CJK punctuation do not block a match.

Guards:

- Two different non-empty PMIDs are **never** merged on title similarity.
- Two different valid DOIs are only merged through the fuzzy title/author rules,
  and the decision records both DOIs; a preprint/published pair is the normal
  case and is marked `preprint_and_published`.
- A shared topic, shared venue, or one shared author is not enough.
- Short or generic titles require the stricter 0.97 branch.
- Pairs with similarity ≥ 0.80 that were not merged are written to
  `near_miss_pairs` with the reason (`distinct_pmid`, author mismatch, year
  mismatch, below threshold). This is the human arbitration queue.
- All rows are kept. A duplicate is not deleted: its id appears in
  `merged_records[*].record_ids`, and the duplicate group points at the
  canonical record.

Canonical member: the first record by input order after grouping; every member
keeps its own provenance. `dedup_groups[*].canonical_id` is explicit.

### 4. Conflict resolution

For every field, all observed values are kept in `field_provenance[field]`,
each with `source_db`, `source_field`, `raw_value`, `normalized_value`,
`request`, `query`, `record_id` and `selected`.

Selection rules:

| Field | Rule (applied in order) |
|---|---|
| `title` | longest cleaned title; all-caps/markup titles penalised; then source priority; then input order |
| `abstract` | longest abstract; then source priority; then input order |
| `authors` | most complete author list; then source priority |
| `year` | majority value; tie → source priority; then input order |
| `doi` | valid DOI pattern first; published record before preprint; then source priority |
| `pmid`, `arxiv_id` | source priority; then input order |
| `venue` | non-preprint record first; then source priority |
| `publication_type` | published type before `preprint`; then source priority |
| `url` | source priority |

Default source priority (highest first):
`crossref, pubmed, europepmc, openalex, semantic_scholar, publisher, scopus,
web_of_science, arxiv, google_scholar`, then any unlisted source in input order.
`case.json.source_priority` overrides the global order;
`case.json.field_priority` overrides it per field. The effective order is echoed
in `parameters`.

A conflict is recorded when a single-valued field has more than one distinct
normalised value. `abstract` differences are **not** conflicts (one abstract may
be a truncated version of another); the longest is selected and the alternatives
remain in provenance. Conflicts carry `severity` (`high` for identifiers/year,
`medium` otherwise), `selected`, `selected_source`, `resolution`, and
`needs_review`. A high-severity conflict forces overall `status=partial`.

### 5. Coverage matrix

`coverage_matrix.sources[*]` reports, for every source:

- status and error;
- records returned;
- `fields_present[field]` / `fields_missing[field]` counts;
- `unique_works_only_here` — works found in this source and no other.

`coverage_matrix.by_field[field]` reports `sources_with_field`,
`sources_without_field`, and two ratios:

- `coverage_ratio_all_sources`: includes failed sources (honest denominator);
- `coverage_ratio_active_sources`: only sources with status `ok`/`partial`/`empty`.

A field that is present in one source and absent in four is a coverage finding,
not a reason to drop the field. Works found in only one database are listed in
`coverage_matrix.single_source_works`.

### 6. Status and ordering

- `ok`: records exist, all sources `ok`/`empty`, no high-severity conflict.
- `partial`: records exist but a source failed, a source is partial, or a
  high-severity conflict remains.
- `empty`: no records and no source failed; no merge is possible.
- `error`: `case.json` missing/unreadable, or every present source failed.

Deterministic ordering: works by first input record (`W0001`, `W0002`, …);
sources by priority then name; conflicts by work then field; evidence by work;
JSON keys stable. Same input produces the same semantic output. The run
timestamp in `change_records` changes by design.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing | Write `status: "error"`, `missing: ["case.json"]`, empty lists, no fabricated records. |
| `case.json` unparseable | Same, with the parser message in `uncertainty`. |
| `databases` absent but flat records present | Group records by `source`; unlabelled records go to `unspecified`. |
| A source block is empty | Status `empty`, retained in source status and coverage; not treated as failure. |
| A source has `error`/`timeout`/403 | Status preserved; overall `partial`; listed in `missing` and `uncertainty`; never silently dropped. |
| Duplicate input record ids | Suffix `#2`, `#3`; keep `input_id`; provenance uses the unique id. |
| Record has no title | Kept, `title=""`, counted in `missing`, not merged fuzzily. |
| Record has no source | Goes to `unspecified`; a warning-style uncertainty is added. |
| Two valid but different DOIs in one fuzzy group | Both kept in provenance; conflict high; `needs_review=true`. |
| `output_contract` names unknown keys | Echo verbatim, fill recognised keys, set the rest to `null`, list in `contract_compliance.unmapped`. |
| Output directory not writable | The script raises; the caller must report the permission failure. It must not claim success. |

## Limits

- This is **not** a live federated search. It cannot page, retry, authenticate,
  or discover records that the supplied responses do not contain.
- Recall cannot be estimated from these responses alone. The coverage matrix
  measures field presence across the supplied sources, not global database
  coverage. Use the coverage/omission Skill when a frozen reference set exists.
- Fuzzy matching is lexical. It handles punctuation, case, word order and
  preprint suffixes, not semantic equivalence or translated titles.
- Conflict resolution chooses a deterministic value; it does not prove that the
  chosen value is scientifically correct. High-severity conflicts are flagged
  for human review.
- No claim is made about database licences, terms of use, or the completeness of
  any provider's index.
- Standard library only; no network; no credentials; no hidden state.

## Minimal example (synthetic, not a formal case answer)

```bash
python "/skills/weekly-skill/scripts/run.py" \
  --input "/skills/weekly-skill/examples/mini_case.json" \
  --task "/skills/weekly-skill/examples/none.md" \
  --out /tmp/federated_mini
python "/skills/weekly-skill/scripts/validate.py" \
  --input "/skills/weekly-skill/examples/mini_case.json" \
  --result /tmp/federated_mini/result.json
```

The synthetic case has 5 sources and 6 records. Crossref and PubMed share one
DOI; Crossref and OpenAlex share one title with a one-year disagreement; arXiv
times out; Semantic Scholar returns 403. Expected: `unique_works=4`,
`duplicate_records_merged=2`, one high-severity `year` conflict, `arxiv=timeout`
and `semantic_scholar=permission_denied` retained in source status, and overall
`status=partial`. See `examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py            merge engine, provenance, coverage, artifacts
scripts/validate.py       independent structural checks
scripts/selftest.py       synthetic end-to-end test
references/method.md      decision rules and thresholds
references/output-contract.md
references/failure-modes.md
examples/mini_case.json   synthetic input
examples/expected.md      synthetic expected output
```

Version 1.0.0. Python 3.10+; standard library only.
