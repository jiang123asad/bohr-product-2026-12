# Labeling guide

This guide defines the three labels and the boundary rules used by
`scripts/screen.py`. It is written so that a second reviewer can reproduce a
decision from the record and the quoted evidence.

## 1. The unit of judgment

Judge the **work**, not the export row. A work may appear as a preprint, a
publisher version, a duplicate export, or several reports. The work gets one
relevance judgment; each export row still gets its own disposition
(`duplicate_of` + `exclude/duplicate_version`) so that the input is fully
accounted for.

## 2. Facets

For each candidate, fill five facets:

| Facet | Question | Values |
|---|---|---|
| `object` | Is the paper about the same topic/entity as the question? | match / partial / mismatch / unknown |
| `population` | Same people, species, materials or sample type? | match / partial / mismatch / unknown |
| `method` | Does the design answer the question (RCT, cohort, simulation, synthesis, etc.)? | match / partial / mismatch / unknown |
| `outcome` | Is the outcome the question asks about reported? | match / partial / mismatch / unknown |
| `time` | Is the publication inside the stated range? | match / partial / mismatch / unknown |

A title keyword hit is not a facet match. The abstract must show that the paper
actually studies the object and reports the outcome.

## 3. Decision tree

```
1. Is it a duplicate/version of another record?
   yes -> exclude / duplicate_version / R7 (keep the canonical work)
2. Is it retracted, an editorial, a comment, an erratum or a news item?
   yes -> exclude / non_research / R8
3. Is the object clearly different (keyword only)?
   yes -> exclude / out_of_scope / R1
4. Is the population/species incompatible with the question?
   yes -> exclude if the object is also weak; otherwise maybe / method_reference / R2
5. Is the design incompatible with the eligibility criteria?
   yes -> exclude if the object is weak; otherwise maybe / method_reference / R3
6. Is it outside the stated time range?
   yes -> maybe / background / R4 if otherwise relevant; exclude if also weak
7. Is it a review/background item and the question does not ask for synthesis?
   yes -> maybe / background / R5
8. Is the abstract missing or uninformative?
   yes -> maybe / insufficient_info / R6 (confidence <= 0.45)
9. Is it direct, with an informative abstract and confidence >= 0.60?
   yes -> keep / core_evidence / R0
10. Otherwise -> maybe / background or method_reference / R11
```

## 4. Boundary cases

### Title keyword only

A paper titled "Hypertension-related genes in breast cancer" is not a study of
hypertension treatment. If the abstract says the work concerns tumour genomics,
label `exclude/out_of_scope`, even though the title contains the query term.

### Review versus primary study

A systematic review can be the best evidence for a broad question, but it is not
a primary trial. If the question asks "does X reduce Y in adults", a review is
`maybe/background` unless the question explicitly asks for a synthesis. If the
question asks "what is the pooled effect", a review can be `keep/core_evidence`.

### Preprint and published version

Same work, two rows: keep the published version as canonical, label the preprint
`exclude/duplicate_version`, and record both ids in `duplicates`. If only the
preprint exists, it can be `keep` but its `is_preprint` flag and lower design
score remain visible.

### Same study, multiple reports

Two reports of one trial (e.g. primary outcome and long-term follow-up) are not
duplicates. Keep both if each reports a distinct, relevant outcome; link them in
`notes` or `version_role` only when the identifiers or title/author/year clearly
show the same study. Do not merge two different studies that share a topic.

### Missing abstract

Judge from the title. If the title is clearly out of scope, `exclude` with
confidence >= 0.6. If the title is relevant but the result is unknown,
`maybe/insufficient_info` with confidence <= 0.45 and `R6`. Never infer the
result from the title.

### Missing year

Set `time: unknown`. Do not exclude solely because the year is missing; instead
lower confidence and list the id in `missing.missing_year_ids`. If the case has a
hard year range and the year is unknown, the record stays `maybe` until verified.

### Conflicting annotations

If the input contains two different labels for the same record, record the
conflict. If the agent can resolve it from the abstract, do so and note the
evidence; otherwise use `maybe/conflict` with `R9`. Never average labels into a
new label without a rule.

### Protocol, conference abstract, negative result

- Protocol: `maybe/method_reference` unless the question is about design.
- Conference abstract: `maybe` if it is the only evidence; lower design score.
- Negative result: still relevant if it answers the question; do not exclude a
  well-designed negative study because the direction is inconvenient.

### Older seminal work

A foundational older paper can be `keep` when it is the primary source of the
method or evidence, even if it is outside a soft recency preference. The time
range in the criteria is a hard criterion; a recency preference is not.

### Non-English records

Use the same rubric. The evidence quote must be verbatim in the original
language. Do not translate inside the quote field; put the translation in
`notes` if needed.

## 5. Confidence

Confidence is a judgment aid, not a probability:

| Range | Meaning |
|---|---|
| 0.80–1.00 | Direct evidence, informative abstract, all core facets match |
| 0.60–0.79 | Direct or strong indirect, one facet partial |
| 0.40–0.59 | Indirect, missing abstract, or unresolved conflict |
| 0.20–0.39 | Title-only, ambiguous object, or mostly unknown |

A `keep` requires >= 0.60. A `maybe` can have any confidence; a low-confidence
`maybe` is the first item a human should review.

## 6. Calibration and review

1. Run the heuristic baseline and the agent judgments on the same records.
2. Compare labels. Every disagreement is a calibration case; record which facet
   drove the difference.
3. If two reviewers are available, compute percent agreement and Cohen's kappa on
   a 10–20 record pilot before judging the full set.
4. Review the `maybe` queue first: it is intentionally the smallest set that
   still protects recall. A large `maybe` queue means the criteria or the
   abstracts are insufficient, not that the ranker is broken.
5. Do not tune thresholds on the formal test cases. Tune on a separate pilot or
   on the synthetic example.

## 7. Common errors

| Error | Correction |
|---|---|
| Ranking by title keyword overlap | Judge object, population, method, outcome and time |
| Treating a review as a primary study | Use `maybe/background` unless synthesis is requested |
| Counting a preprint and its published version as two works | Merge into one version group |
| Excluding a paper because the abstract is missing | Use `maybe/insufficient_info` |
| Dropping duplicate rows from the output | Keep every row, mark `duplicate_of` |
| Reporting a precision@k without gold labels | Report `null` and explain |
| Hiding a large tie | Disclose `tie_group` and the deterministic tie-break |
