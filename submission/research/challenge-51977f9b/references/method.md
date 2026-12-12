# Method — snapshot systematic review

## 1. Scope statement

This package is a **protocol-like** review over one supplied snapshot. It does
not run a live search, does not retrieve databases, and does not perform dual
human screening. Its output fields `snapshot_only: true`, `live_search: false`,
`dual_human_screening: false` are validation invariants.

## 2. Criteria normalisation

Accepted shapes:

- `criteria.include` / `criteria.exclude` lists of strings or objects;
- `criteria.inclusion_criteria` / `exclusion_criteria`;
- `criteria.inclusion` / `exclusion`;
- a list of objects with `kind: include|exclude`.

Defaults: id `I1..`/`E1..`, dimension `general`, text from `criterion` or `text`,
terms `[]`. A dimension can be `population`, `intervention`, `comparator`,
`outcome`, `design`, `year`, `language`, `general`.

## 3. Screening algorithm

```
if supplied_label in {include, exclude, maybe}:
    record that label, label_source=supplied
else if title+abstract empty:
    maybe / insufficient_info
else if any exclude criterion term present:
    exclude / E#
else if any include criterion fails:
    exclude / I#_not_met
else:
    include / all_criteria_met
```

Term matching is case-insensitive substring over title+abstract. Year uses
`min_year`/`max_year`; a missing year fails a year criterion. Language uses the
declared `language`; if absent, the criterion is treated as not stated and does
not fail (to avoid silently excluding unknown-language records), but the
condition is recorded.

Full text:

```
if TA == include:
    if not fulltext_available:
        exclude at full_text / fulltext_not_available
    else:
        re-run criteria on title + fulltext
        include or exclude
```

Every exclusion has a code and a `locator`. `maybe` records are not included.

## 4. Deduplication

Two records are duplicates when:

- normalised DOI equality (lower-case, URL/`doi:` stripped); or
- normalised title equality (NFKC, lower-case, punctuation removed) and same year.

Canonical = first in input order. Duplicates get a screening row with
`ta_decision: duplicate`, `stage: deduplication`, `final_decision: exclude`.
They count in `duplicates_removed`, not in `screened`.

## 5. PRISMA-like equations

```
identified          = duplicates_removed + screened
screened            = excluded_title_abstract + fulltext_assessed
fulltext_assessed   = excluded_fulltext + included
```

`excluded_title_abstract_by_reason` and `excluded_fulltext_by_reason` are
Counter dictionaries; their sums must equal the corresponding totals.

`prisma_flow.reconciliation` stores the computed values; `counts.flow_reconciled`
is true only if all three equal the reported values.

## 6. Extraction

Fields: record_id, title, authors, year, doi, design, population, intervention,
comparator, outcome, sample_size, effect, locator.

- Missing values → `not_reported`.
- Intervention falls back to `biochar` only when the word is present in the
  record text; this is a documented transformation, not a guess.
- Effect is copied from the record's `effect` field; no conversion, no p-value
  recomputation.
- One row per included study, exactly.

## 7. Risk of bias

Domains and cue logic are in SKILL.md. Each domain stores
`{judgement, basis, locator}`. Basis is a real sentence from the supplied text or
`Not reported in the supplied text.` Locator is a real block locator; for
`not reported` it is the record's title/abstract anchor.

Overall aggregation:

```
if any high: high
elif any some_concerns or (low and unclear): some_concerns
elif all unclear: unclear
elif all low: low
else: unclear
```

Meta-analyses are marked `unclear` overall with an explicit note that AMSTAR-style
appraisal was not performed. This is an honest limitation, not a quality verdict.

## 8. Synthesis

- Group included studies by `outcome` (default `not_reported`).
- Direction: explicit `direction` if supplied; else null cue → `no_effect`;
  increase cue → `increase`; decrease cue → `decrease`; else `unclear`.
- Claim text reports the vote count and says it is not a pooled effect.
- Confidence label: `low` if < 3 studies, `moderate` if >= 3. No `high` label is
  used for a vote count.
- No meta-analysis, no pooled CI, no heterogeneity statistic, no GRADE.

## 9. Determinism

Record order, screening rows, PRISMA counts, extraction and RoB rows follow input
order. Claim ids are assigned in outcome order. Only `change_records[].at` varies.
The self-test compares screening signatures across runs.
