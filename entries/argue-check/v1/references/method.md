# Method — argument consistency and claim–evidence review

## 1. Parsing

The manuscript is segmented into section blocks. Canonical mapping:

```
abstract/summary -> abstract
introduction/background -> introduction
methods/method/materials and methods/methodology/study design -> methods
results/findings -> results
discussion -> discussion
conclusion/conclusions -> conclusion
```

Numbered headings and common Chinese headings (`摘要`, `引言`, `方法`, `结果`,
`讨论`, `结论`) are recognised. Each sentence keeps its locator
`manuscript#p<page>/§<section>/¶<para>/s<index>`.

Core sections: abstract, methods, results, discussion, conclusion. Missing ones
produce one `missing_section` issue with no quote.

## 2. Claim inventory

Every sentence in abstract/results/discussion/conclusion gets:

- id `A01...`;
- section, text, locator;
- types from cue families;
- direction;
- percentages (`numbers`) and other quantities (`quantities`);
- `hypothetical` and `attributed_other` flags.

Cue families:

| Type | Cues |
|---|---|
| numeric | percentage, exact p-value, effect measure, percentage point |
| universal | all, every, always, universal, regardless, 所有/全部/普遍 |
| causal | cause, drive, lead to, result in, attributable, responsible, reverse, 导致/驱动/逆转 |
| certainty | prove, demonstrate, establish, confirm, guarantee, conclusively |
| hedged | suggest, may, might, potential, possible, associated |
| recommendation | should, must, recommend, policy, apply |

Direction: null cue -> 0; increase -> +1; decrease -> -1; both/neither -> unknown.

## 3. Claim–evidence ledger

For each abstract/discussion/conclusion claim, candidate evidence is searched in
results; methods are also searched when the claim describes a design/measurement
without an effect direction. Candidates are ranked by:

1. shared content terms and coverage;
2. shared adjacent-term bigrams (so `soil degradation` beats generic `soil`);
3. same numeric label/value;
4. same direction and direction-target overlap.

Statuses:

| Status | Rule |
|---|---|
| `supported` | coverage >= 0.45, at least two shared terms, no matching numeric/direction contradiction; numeric claims need an equal matching value |
| `partially_supported` | topic overlap exists but scope/certainty/coverage is incomplete |
| `contradicted` | same-label value differs, or direction conflicts on a compatible target |
| `not_found` | no candidate; or the closest sentence explicitly says the outcome was not measured |
| `unverified` | candidate exists but cannot be checked from supplied text |
| `assumption` | explicit hypothesis/illustration; excluded from factual support |

A lexical link is a candidate, not proof of semantic entailment. Links with
status `not_found`, `unverified` or `contradicted` that are not already covered
by an issue are copied to `review_gaps`; they do not raise `status` to an issue.

## 4. Aim coverage

Introduction sentences with `we/this study aim/test/examine/investigate/...` or
`primary aim/objective/question/hypothesis` cues are matched against
results/discussion by the same overlap function. A score below two shared terms
and coverage 0.25 becomes `not_addressed` in `aims.csv` and `review_gaps`.

## 5. Numeric and statistical consistency

Quantities are extracted with `kind` in `percent`, `percentage_point`, `pvalue`
and `effect`; each carries a local measure label and exact operator. Confidence
levels such as `95% CI` are ignored as outcomes.

1. **Legacy soil outcomes**: abstract/discussion percentages are paired with the
   first same-outcome results percentage.
2. **Generic label pairing**: any abstract/discussion/conclusion quantity with
   the same kind and local label as a results quantity is compared; unequal
   values -> `inconsistent_number` high.
3. **Sentence fallback**: when both sentences carry one quantity of the same
   kind and share at least three content terms, compare them even if a label is
   missing.
4. **Discussion unspecified percentage**: compared only with a topically
   overlapping results sentence; absent -> `number_not_in_results` high.
5. **Statistical wording**:
   - same sentence claims significance with `p > 0.10`, or claims no
     significance with `p < 0.001` -> `statistical_inconsistency` high;
   - abstract claims significance without a p-value, while the matched results
     sentence reports `p > 0.10` -> `statistical_inconsistency` high.

Years, sample sizes and p-values not tied to the same label/sentence are not
compared as outcomes.

## 6. Direction and scope

- Same-topic direction reversal, or an effect claim paired with a null result,
  with compatible direction targets and no near-scoring same-direction
  candidate -> `direction_mismatch` high.
- Universal sentence in abstract + limited/null result cue -> 
  `scope_contradiction` high.
- Universal sentence in abstract with no limited cue -> `overgeneralization`
  medium.
- Universal sentence in conclusion -> `overgeneralization` high.
- Recommendation cue in conclusion -> `policy_overreach` medium.

Limited cues include single-site/centre, one site/trial, subsoil, no significant
change, n=1-4, laboratory, pilot, exploratory, post hoc, subgroup, short-term,
单中心/单一/底土/无显著/探索性/亚组.

## 7. Certainty and causality

- Certainty cue in abstract -> `certainty_overclaim` high; in conclusion ->
  medium. The result sentence with the highest lexical overlap is attached.
- Causal cue in discussion/conclusion while results contain no mechanism cue
  (mechanism, mediate, pathway, isotope, tracer, structural equation) ->
  `causal_language` medium.
- Hypothetical/illustration sentences and prior-work attribution without a
  current-study cue are excluded from these overclaim/causal triggers.

## 8. Unmeasured outcomes

If abstract/conclusion claim "degradation" and results either omit it or say
it was not measured/assessed, emit `unmeasured_outcome` high. The generic
claim–evidence ledger records the same situation as `not_found` for outcomes
outside this fixed term.

## 9. Sample size

Methods `n = X` or `X plots/participants/samples/sites/patients/adults/...` vs
results `n = Y` or `Y units`. Only disjoint sets trigger
`sample_size_mismatch` medium; result counts that match a methods total/arm
count are treated as reconcilable subgroups to avoid false positives.

## 10. Severity, status and review gaps

```
overall = high if any high, else medium if any medium, else low, else none
status = partial if issues or review_gaps, else ok
```

A high issue means the manuscript's own sections disagree or overstate the
reported evidence. `review_gaps` are unresolved links, not confirmed defects.
`not_checked` lists external citations, raw data/tables/figures and absent
sections.

## 11. Output contract

The contract is preserved verbatim. Known aliases are materialised with real
copied values; unknown keys stay `null`. `contract_compliance.checks` records
each key's presence, type, non-empty state and alias target. `complete` means
every requested key exists; `all_non_empty` is stricter.

## 12. Determinism

Sections and claims follow manuscript order; issues follow the check order in
`review()`, then generic numeric, direction and statistical checks. Only
`change_records[].at` varies.
