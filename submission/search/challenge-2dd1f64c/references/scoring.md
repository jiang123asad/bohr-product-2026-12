# Scoring and ranking

The score is a transparent priority aid, not a claim of scientific quality. It is
computed from the agent's facet judgments plus metadata that is present in the
input. No citation count, journal impact factor or other external signal is used,
because the case does not provide them and the Skill must not invent them.

## 1. Label first, score second

Records are ordered by label group first:

```
keep  <  maybe  <  exclude
```

This is deliberate. A lexical or design score must never push an irrelevant paper
above a retained one. Within a group, the score orders records:

```
label_group, score desc, year desc, normalized_title asc, id asc
```

The last three keys are deterministic, so two runs on the same input produce the
same order. Each `(label, score)` tie has one stable `tie_group` (`T01`, `T02`,
...) even when exclusion-sublabel ordering makes equal-score rows non-adjacent.
Regardless of score, `confidence < 0.60` downgrades a would-be `keep` to
`maybe/insufficient_info` with `R6`.

## 2. Formula

$$
S = 100 \times (0.50\,rel + 0.15\,design + 0.15\,method + 0.08\,recency + 0.07\,evidence + 0.05\,metadata)
$$

| Component | Weight | Values | Why |
|---|---:|---|---|
| `rel` | 0.50 | direct 1.0, indirect 0.55, irrelevant 0.0 | Relevance dominates; the other components only order within a relevance tier |
| `design` | 0.15 | RCT 1.0; cohort/observational 0.85; primary article 0.88; systematic review 0.68 (0.90 if synthesis requested); narrative review 0.48; conference abstract 0.55; protocol 0.40; editorial 0.15; unknown 0.45–0.65 | Study design determines what the paper can support |
| `method` | 0.15 | match 1.0; partial 0.55; mismatch 0.10; unknown 0.50 | Whether the design matches the question's method facet; reviews are capped at 0.60 only when no synthesis was requested |
| `recency` | 0.08 | in range 1.0; <=5 y 1.0; <=10 y 0.8; <=20 y 0.6; older 0.4; out of range 0.2; unknown 0.5 | Recency is a preference, not a hard criterion, unless the criteria state a range |
| `evidence` | 0.07 | quantitative abstract 1.0; qualitative abstract 0.75; short abstract 0.55; title only 0.25 | A result with a number or a clear finding is easier to use |
| `metadata` | 0.05 | fraction of title, abstract, year, DOI, venue, authors present | Missing metadata lowers confidence and auditability |

Excluded records are capped at 59 so that an excluded record cannot outscore a
retained one even if its components are strong. Duplicate rows are placed after
other excluded records via `sublabel=duplicate_version`.

## 3. Worked examples (synthetic)

**Direct randomized trial (`p1`).** rel=1.0, design=1.0, method=1.0,
recency=1.0, evidence=1.0, metadata=1.0 → 100.0, `keep/core_evidence`.

**Systematic review (`p3`) for a question that asks for a primary trial.**
rel=0.55 (indirect/background), design=0.68, method=0.55, recency=1.0,
evidence=1.0, metadata=1.0 → 65.95, `maybe/background`.

**Animal study (`p4`) for a human question.** rel=0.0, design=0.88, method=0.10,
recency=1.0, evidence=1.0, metadata=1.0 → 34.70, `exclude/out_of_scope`.

These numbers are from `examples/mini_case.json`, which is synthetic.

## 4. k and precision

`review_k = min(10, N)`. `top_k_ids` lists the first k records. The Skill reports
`precision_at_k: null` and `ndcg_at_k: null` when the case has no gold labels,
because a metric computed against the Skill's own labels would be circular. When
a case does provide gold labels, a reviewer can compute:

$$
P@k = \frac{|\text{relevant} \cap \text{top-}k|}{k}
$$

and nDCG@k with the provided graded relevance. The Skill does not fill these
fields from guesses.

## 5. Stability

The score is deterministic given the same input and judgments. The output records
the weights, the tie-break and the input hash in `change_records`. To audit:

1. Re-run with the same `case.json` and `judgments.json`.
2. Compare the ordered `(id, label, score)` list; it must be identical.
3. Change one judgment and confirm that only the affected record and its
   neighbors move; a global reshuffle indicates a bug.

## 6. What the score does not mean

- It is not a probability that the paper is correct.
- It is not a journal-quality or citation-impact score.
- It does not replace full-text eligibility assessment.
- A high score for an excluded record is possible in `score_parts`; the label
  group still keeps it below retained records. Read `label` and `sublabel`
  together, not the score alone.
