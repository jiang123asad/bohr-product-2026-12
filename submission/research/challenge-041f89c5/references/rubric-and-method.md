# Topic Definition, Novelty Boundary & Feasibility Method Reference (v4.0)

1. **Falsifiable Problem Definition**: Every research idea is decomposed into object, variables (IV/DV/confounders), baselines, primary outcomes with units, success thresholds, and explicit falsification criteria.
2. **Comparability-Aware Prior-Work Matrix**: Compare across task, object/population, method, data/scale, metric, and key result. Explicitly flag `not_comparable` pairs and explain why.
3. **Novelty Taxonomy & Contrary Evidence**: Separate true method/data innovation from domain transfer or engineering integration. Enforce `global_novelty_claim: false` and `live_search: false`. Register all contrary/negative evidence from supplied sources.
4. **Conditional Feasibility & Deterministic Arithmetic**: Audit all 6 prerequisite dimensions in `assets/feasibility_checklist.json`, distinguishing verified facts from explicit assumptions, and verify every quantitative resource inequality via `toolkit.py check-constraints`.
