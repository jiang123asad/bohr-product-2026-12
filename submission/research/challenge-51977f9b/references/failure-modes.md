# Failure modes — systematic review

## Input and scope

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No records | `status: empty`, no flow fabricated |
| No `criteria` | empty criteria lists; every record would include — this is reported in uncertainty; validator warns that criteria are absent |
| `search_log` absent | one supplied-snapshot row; no live search claimed |
| A search log claims live counts | copied as `supplied: true`; the Skill does not re-execute it |
| Full text path missing | `fulltext_available` false unless explicitly set; full-text exclusion `fulltext_not_available` |
| PDF without text layer | treated as unreadable/unavailable; never silently included |
| Missing year | year criterion fails (`I#_not_met`); listed in screening reason |
| Missing title/abstract | `maybe/insufficient_info`, not included |

## Screening

| Situation | Behaviour |
|---|---|
| Exclusion term matches | `exclude` with the exclusion id |
| Inclusion term absent | `exclude` with `<id>_not_met` |
| Supplied label | recorded with `label_source: supplied`; not called human screening |
| Duplicate DOI | duplicate at deduplication; retained in screening.csv |
| Duplicate title+year | same |
| `maybe` | kept as maybe; not included; no full-text stage |
| Full text passes | include |
| Full text fails outcome criterion | exclude at full_text with criterion id |

## PRISMA

If any equation fails:

- `prisma.reconciliation` shows the computed value that differs;
- `counts.flow_reconciled` is false;
- status becomes `partial`;
- uncertainty names the failed equation.

Never fix a flow failure by deleting a screening row.

## Extraction

- Missing field → `not_reported`, not copied from another study.
- A meta-analysis's sample size is the number of studies if supplied; otherwise
  `not_reported`.
- Effect strings are copied verbatim; no unit conversion or p-value recomputation.
- Extraction covers exactly the included ids; validator fails otherwise.

## Risk of bias

| Situation | Behaviour |
|---|---|
| No relevant sentence | `unclear` with "Not reported in the supplied text." |
| Conflicting cues | low cue is checked first; if a low cue exists it wins; this is a heuristic, not a judgement |
| Meta-analysis | overall `unclear`, explicit "AMSTAR not performed" note |
| Domain locator | always present; `#title-abstract` when nothing is reported |
| Invalid judgement | validator error |

Risk of bias is an appraisal aid. It is not a Cochrane/ROBINS-I assessment and
must not be presented as one.

## Synthesis

- No included studies → one `gap` claim, `partial`.
- Direction unknown → `unclear` count, not forced into increase/decrease.
- Vote count is explicitly labelled; no pooled effect, CI, I² or GRADE.
- Confidence `high` is never used for a vote count.
- `meta_analysis: true` is a validation error.

## Contract and validation

`validate.py` fails on:

- record coverage mismatch;
- any PRISMA equation or reason-sum mismatch;
- an exclude without a reason code or locator;
- an include without full text;
- extraction/RoB not covering exactly the included set;
- a missing RoB domain or invalid judgement;
- a claim citing a non-included record;
- `snapshot_only` not true, `live_search` or `dual_human_screening` not false;
- a contract not preserved verbatim.

## What is never done

- No live search, database query, or claim of exhaustive retrieval.
- No dual human screening or inter-rater kappa.
- No meta-analysis, pooled effect, or GRADE certainty.
- No invented record, DOI, effect, sample size or RoB judgement.
- No official score or baseline claim.

## Permissions and APIs

There are no network or API calls. If an input path cannot be read (permission
denied, removed, or unreadable), the file is recorded as unreadable or missing,
the result is `partial`, and the Skill does not retry, request credentials, or
invent content.