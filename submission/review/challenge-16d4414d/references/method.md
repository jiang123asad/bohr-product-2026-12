# Method — cross-section consistency

## 1. Parsing

The manuscript is segmented into section blocks. Canonical mapping:

```
abstract/summary -> abstract
introduction/background -> introduction
methods/method/materials and methods -> methods
results/findings -> results
discussion -> discussion
conclusion/conclusions -> conclusion
```

Each sentence keeps its locator
`manuscript#p<page>/§<section>/¶<para>/s<index>`.

Core sections: abstract, methods, results, discussion, conclusion. Missing ones
produce one `missing_section` issue with no quote.

## 2. Claim inventory

Every sentence in abstract/results/discussion/conclusion gets:

- id `A01...`;
- section, text, locator;
- types from cue families;
- direction;
- percentages with outcome phrase.

Cue families:

| Type | Cues |
|---|---|
| numeric | `\d+%` |
| universal | all, every, any, always, universal, regardless, 所有/全部 |
| causal | cause, drive, due to, because, leads to, results in, reverse |
| certainty | prove, demonstrate, establish, confirm, guarantee, conclusively |
| hedged | suggest, may, might, potential, possible, associated |
| recommendation | should, must, recommend, policy, apply |

Direction: null cue → 0; increase → +1; decrease → -1; both/neither → unknown.

## 3. Number comparison

Percentages are paired by outcome phrase (soil organic carbon, soil carbon,
dissolved organic carbon, degradation, leaching, respiration, SOC).

1. **Abstract vs results**: for each abstract % with a metric, find the first
   results % with the same metric. Unequal values → `inconsistent_number` high.
2. **Discussion vs results**: same pairing. Unequal → `inconsistent_number` high.
3. If a discussion % has no metric, compare its value with all result
   percentages. If absent → `number_not_in_results` high.

Only percentages are compared; years, n, and p-values are not treated as outcomes.

## 4. Scope

- Universal sentence in abstract + any limited/null result cue (`one site`,
  `single trial`, `subsoil`, `no significant change`, `n = 2`, `laboratory`) →
  `scope_contradiction` high.
- Universal sentence in abstract with no limited cue → `overgeneralization`
  medium.
- Universal sentence in conclusion → `overgeneralization` high (conclusions are
  held to the strongest boundary requirement).
- Recommendation cue in conclusion → `policy_overreach` medium.

## 5. Certainty and causality

- Certainty cue in abstract → `certainty_overclaim` high; in conclusion → medium.
  The quoted results sentence is attached when a direction-compatible sentence
  exists.
- Causal cue in discussion/conclusion while the results contain no mechanism cue
  (mechanism, mediate, pathway, isotope, tracer, structural equation) →
  `causal_language` medium.

## 6. Unmeasured outcomes

If abstract/conclusion claim "degradation" and the results either do not mention
it or explicitly say it was not measured/assessed → `unmeasured_outcome` high.
This catches "not measured" as a claim that still needs removal, not as support.

## 7. Sample size

Methods `n = X` or `X plots/participants/samples/sites` vs results `n = Y`.
Different sets → `sample_size_mismatch` medium. If the results give no n, the
check is `pass` with `results n=[]` (not applicable in practice).

## 8. Severity and status

```
overall = high if any high
        = medium if any medium
        = low if any low
        = none otherwise
status = partial if issues else ok
```

A high issue means the manuscript's own sections disagree or overstate the
reported evidence. It is not an external truth claim.

## 9. Determinism

Sections follow the manuscript order, then canonical order for the table. Claims
follow section order (abstract, results, discussion, conclusion) and sentence
order. Issues follow the check order in `review()`. Only
`change_records[].at` varies.
