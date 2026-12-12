# Method — scoped novelty assessment

## 1. Scope

- Compared object: proposal claims.
- Comparison set: `prior_work`/`related_work`/`literature` supplied in the case.
- Verdict scope: `supplied prior-work corpus (N works)`.
- `global_novelty_claim: false`, `live_search: false` always.

## 2. Proposal normalisation

```
proposal = case.proposal | case.manuscript | case.submission
title, abstract, methods, data, context, evaluation_plan
claims = proposal.claims | contributions | findings | key_claims
```

Claim list items may be strings or objects (`claim_id`/`id`, `text`/`claim`,
`type`). If absent:

1. split the abstract into sentences;
2. keep sentences matching
   `(we|this study|this paper|here).*(propose|present|develop|introduce|show|demonstrate|combine|hybrid|validate|apply)`;
3. if none, first three sentences;
4. cap at 8.

## 3. Claim typing

| Type | Cues |
|---|---|
| performance | `%`, p-value, improve/reduce/outperform/error/accuracy/F1/AUC |
| validation | validate/evaluate/benchmark/test/across N/field trial |
| method | develop/propose/introduce/combine/hybrid/framework/model/algorithm |
| application | apply/deploy/use case/scale |
| default | method |

An explicit `type` wins.

## 4. Prior-work normalisation

Body = title + abstract + claim texts. Terms are stemmed and stopword-filtered.
Structured fields (`methods`, `outcome`, `data`, `context`) are preserved for
difference notes but the lexical comparison uses the body.

## 5. Similarity

For claim terms C and prior terms P:

```
coverage = |C ∩ P| / |C|
jaccard  = |C ∩ P| / |C ∪ P|
```

Coverage is asymmetric and answers "how much of the claim is anticipated by this
prior". Jaccard penalises long, diffuse prior records less. Both are reported.

Stemming is deliberately light (`-s`, `-es`, `-ies`, `-ed`, `-ing`, `-ation`,
`-ment`, final `e`). It does not use a full stemmer and is language-specific.

## 6. Relation

```
identical    if coverage >= 0.80 and jaccard >= 0.45 and same_method_family
overlapping  if coverage >= 0.55 or jaccard >= 0.35
related      if coverage >= 0.30 or jaccard >= 0.15
distinct     otherwise
```

Method families come from explicit cue phrases (random forest, process-based,
hybrid, deep learning, meta-analysis, field trial, remote sensing). A missing
method family is not treated as a difference in the proposal's favour.

## 7. Claim verdict

```
if no prior: unclear
elif type == performance and support_status == asserted_without_evidence: unclear
elif type == performance and relation in {identical, overlapping} and has number: unclear
elif relation == identical: not_novel
elif relation == overlapping: incremental
elif relation in {related, distinct}:
    novel if len(claim_terms) >= 5 else unclear
if len(claim_terms) < 4: unclear
```

Rationale:

- `not_novel` requires an identical method family and very high coverage.
- `incremental` is the normal case when a prior overlaps but the proposal adds a
  method/data/context element.
- `novel` is conservative: only when the closest prior is merely related/distinct
  and the claim is specific enough to compare.
- Numeric performance claims are not allowed to be "novel" on abstract-level
  evidence; they are `unclear` until the benchmark and proposal evidence exist.

## 8. Differences

For each comparison:

- method elements in the claim but not the prior;
- method elements in the prior but not the claim;
- a note when coverage < 0.6.

The first two are cues, not proof of novelty. They are listed so a human can see
what the lexical score cannot.

## 9. Project verdict

| Claim verdicts | Project |
|---|---|
| all `not_novel` | `not_novel` |
| all `novel` | `novel` |
| all `unclear` | `unclear` |
| mixed / incremental present | `incremental` |

Confidence:

- base 0.60 if prior >= 5, else 0.45;
- cap 0.55 if any claim unclear;
- cap 0.40 if prior < 3;
- `not_novel` all-claims case 0.75.

Confidence is a heuristic, not a probability.

## 10. Missing evidence

Generated when:

- a numeric/performance claim has no proposal evidence;
- a claim is too short (< 6 words) and unclear;
- no prior corpus;
- proposal methods or data are absent;
- no evaluation plan;
- a prior has neither abstract nor claims.

## 11. Determinism

Proposal claim order preserved. Prior order preserved in inputs, comparisons
sorted by coverage desc, Jaccard desc, paper id. Verdicts deterministic. Only
`change_records[].at` varies.
