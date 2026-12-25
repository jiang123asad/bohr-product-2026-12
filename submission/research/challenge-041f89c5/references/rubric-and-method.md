# Topic Definition, Novelty Boundary & Conditional Feasibility Reference (v5.0)

1. **Falsifiable Problem Definition**: Object, IV/DV/confounders, baselines, outcomes & units, quantitative success thresholds, and falsification conditions.
2. **Comparability-Aware Prior-Work Matrix**: Compare task, population, method, data/scale, metric, result; explicitly mark `not_comparable` pairs.
3. **Typed Novelty & Contrary Evidence**: Separate method/data innovation from domain transfer; enforce `global_novelty_claim: false` & `live_search: false`; register contrary/negative evidence verbatim.
4. **Conditional Feasibility Arithmetic**: Audit all 6 prerequisite dimensions and verify every numeric inequality via `toolkit.py check-constraints`.
