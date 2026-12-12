# Method: federated search merge

This document is the normative rule set behind `scripts/run.py`. It describes
what is selected, what is only recorded, and what is deliberately left missing.

## 1. Input model

A case is a set of **source blocks**. Each block has:

- a display name (`source_db`), preserved exactly as supplied;
- a status (`ok`, `empty`, `partial`, `timeout`, `rate_limited`,
  `permission_denied`, `error`);
- an optional query/request (`query`, `query_id`, `request`);
- zero or more records.

The adapter accepts list-of-blocks, dict-of-blocks, a single block with
`records`, nested `response.results`, dict-of-record-id, and a flat record list
with a per-record `source`. It does not guess a database name from a URL; if no
name is present, the block is `unnamed` or `unspecified` and this is visible in
the output.

## 2. Record normalisation

Each canonical field is filled from the first non-empty alias in a fixed order.
The actual raw key is kept as `source_field`, so `articleTitle` and `title` are
distinguishable in provenance. A value that is present but empty (`""`, `[]`,
`{}`) is treated as missing.

Normalisation functions:

- `norm_space`: collapse all whitespace, trim.
- `strip_html`: remove tags and scripts before storing a title/abstract.
- `norm_title`: NFKC, lowercase, remove URLs, preprint markers (`preprint`,
  `medRxiv`, `arXiv`, `v2`, `预印本`, `手稿`), replace punctuation with spaces.
  The display value is not lowercased.
- `norm_doi`: lowercase, strip resolver prefix and `doi:`, URL-decode, trim
  trailing punctuation.
- `norm_arxiv`: lowercase, strip `arXiv:`, strip trailing `vN`.
- `norm_pmid`: keep digits only.
- `parse_year`: first plausible year (1800–2100), including dates such as
  `2024-03-01` and `{"date-parts":[[2024,3,1]]}`.
- `parse_authors`: split strings on `;`, ` and `, or expand lists and
  `{given, family}` objects. Deduplicate while preserving order.
- `norm_type`: controlled vocabulary; unrecognised strings become `unknown`.

## 3. Duplicate rules

### 3.1 Exact identifiers

DOI, PMID and arXiv id are union keys. Same key = same work, confidence ≥ 0.99.
The decision stores the rule, the shared identifier and the two record ids.

### 3.2 Fuzzy title comparison

```
similarity = max(SequenceMatcher(normalised_title_a, normalised_title_b).ratio(),
                 Jaccard(tokens_a, tokens_b))
```

Tokens are alphabetic words of length ≥ 2, CJK bigrams/words and 4-digit years.
The token Jaccard branch makes the rule robust to word order and to titles where
one record adds a subtitle.

### 3.3 Merge table

| Rule | Required | Confidence |
|---|---|---|
| `exact_doi` | equal non-empty DOI | 0.995 |
| `exact_pmid` | equal non-empty PMID | 0.99 |
| `exact_arxiv` | equal non-empty arXiv id | 0.99 |
| `fuzzy_title_author_year` | similarity ≥ 0.92, same first-author last name, year delta ≤ 2 or one year missing | `min(0.97, 0.80 + 0.17×sim)` |
| `fuzzy_title_author` | similarity ≥ 0.97, first author equal or last-name Jaccard ≥ 0.34 | `min(0.95, 0.78 + 0.16×sim)` |
| `fuzzy_title_year_missing_author` | similarity ≥ 0.995, same year, authors missing on one side | 0.70, review flag |

Author comparison uses last names only (the last token of a display name, or the
part before a comma). This tolerates “M. Park” vs “Mina Park” but does not merge
on a shared initial.

### 3.4 Do-not-merge guards

- Different non-empty PMIDs → never merge through fuzzy title.
- Different non-empty arXiv ids → never merge through fuzzy title.
- Same topic / same venue / one shared author → not sufficient.
- Titles shorter than ~6 tokens need the 0.97 branch.
- A pair above 0.80 similarity that fails the merge conditions is recorded in
  `near_miss_pairs` with the exact reason. It is not discarded silently.

### 3.5 Canonical record and group ids

Groups are ordered by their smallest input index. The first member in input
order is the canonical id. `dedup_groups` contains one entry per group (including
singletons); `duplicates` contains only groups with ≥ 2 members. Every input
record id appears exactly once across all `merged_records[*].record_ids`.

## 4. Merge and conflict policy

All values from all members are retained in `field_provenance`. The selected
value is marked `selected: true`. The selection rules are:

1. **Validity first.** A DOI must match `^10\.\d{4,9}/\S+$` to beat an invalid
   string.
2. **Published beats preprint** for DOI, venue and type when both are present.
3. **Completeness** for title (longest cleaned), abstract (longest), authors
   (most names).
4. **Majority** for year; a tie goes to the higher-priority source.
5. **Source priority** for the remaining fields.
6. **Input order** as the final deterministic tie-break.

The default priority is documented in `SKILL.md` and echoed in
`parameters.source_priority_default`. A case may supply `source_priority` or a
per-field `field_priority`. A source name is matched by containment after
lowercasing and removing punctuation, so `Europe PMC`, `europepmc` and
`Europe-PMC` are the same source for priority purposes; the display name is not
changed.

### Conflict definitions

| Field | Conflict when | Severity |
|---|---|---|
| `doi` | more than one distinct normalised DOI | high |
| `pmid` | more than one distinct PMID | high |
| `arxiv_id` | more than one distinct arXiv id | high |
| `year` | more than one distinct year | high |
| `title` | more than one distinct normalised title | medium |
| `venue` | more than one distinct normalised venue | medium |
| `publication_type` | more than one distinct type | medium |
| `authors` | last-name Jaccard < 0.5 between any two lists | medium |
| `abstract` | never a conflict; longest wins | none |
| `url` | more than one distinct URL is recorded, not treated as a conflict | none |

A high-severity conflict sets `needs_review: true` on the work and forces the
overall status to `partial`. The selected value is still written because a
reviewable value is more useful than a null; the alternative values remain in
the conflict record.

## 5. Source status and coverage

`source_status` is derived from the block metadata, not from record counts
alone:

- explicit failure status wins;
- `ok:false` / `success:false` becomes `error`;
- an error string is classified (timeout, rate limit, auth, other);
- otherwise records → `ok`, no records → `empty`.

The coverage matrix counts **field presence per source**, not merged values. A
source that supplied a field for 3 of its 50 records has `fields_present=3` and
`fields_missing=47`; the ratio is deliberately not hidden behind a boolean.

`unique_works_only_here` is the set of merged works whose `source_dbs` has
exactly one member. This is the “single-database literature” list that a
multi-database search must not lose.

## 6. Status rules

| Status | Condition |
|---|---|
| `ok` | non-empty, all sources `ok`/`empty`, no high-severity conflict |
| `partial` | non-empty, but a source failed/partial or a high-severity conflict remains |
| `empty` | zero records and no source failure |
| `error` | input missing/unparseable, or every present source failed |

The status is a statement about the supplied evidence, not a quality score.

## 7. Determinism

- Source rows: priority rank, then display name.
- Works: first input index.
- Members: input index.
- Conflicts: work id, then field name.
- JSON: `ensure_ascii=False`, 2-space indent, stable key insertion.
- The only time-dependent field is `change_records[*].at` and
  `validation.checked_at`; they are run metadata, not data.

A second run on the same input yields the same work order, memberships,
selections, counts and artifacts bytes (artifacts contain no timestamp).

## 8. What is deliberately not done

- No record is created from a query, a title fragment, or a database name.
- No missing year/DOI/author is inferred from another work.
- No relevance label is assigned; merging is identity resolution, not screening.
- No “coverage percentage” is computed against an unknown universe. The matrix
  reports observed presence only.
- No source is dropped because it failed; failure is a first-class output.
