# Deep Research & Conflict Decomposition Method Reference (v5.0)

1. **DAG Sub-Question Decomposition**: Atomic sub-questions with acyclic `depends_on`, parallel groups, target comparison dimensions, and explicit stop rules.
2. **Batched Retrieval & Denominator Accounting**: Reconcile `total_records` vs `unique_works` vs `inaccessible`; separate executed closed-corpus steps from prospective protocols (`live_search: false`).
3. **6-Dim Conflict Decomposition**: Align both sides on population, method, design, comparator, outcome/units, and time window before classifying direct contradiction vs heterogeneity.
4. **Epistemic Claims & Bounded Proposals**: Tag every claim `observed/inferred/insufficient/proposed` (`field_wide: false`); verify quantitative proposal inequalities via `toolkit.py check-constraints`.
