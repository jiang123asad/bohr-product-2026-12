# Systematic Review Method & Rubric Reference (v4.0)

1. **Boolean Search Strategy**: Translate PICO/PECO/SPIDER into database-specific Boolean strings (PubMed `[tiab]`/`[MeSH]`, WoS `TS=`, Scopus `TITLE-ABS-KEY`, OpenAlex) with explicit date/language filters and rationale. Always tag `executed_on_snapshot` vs `prospective_protocol` (`live_search: false`).
2. **Clause Precedence**: Evaluate `duplicate_check` -> `exclusion_clauses (E1..Em)` -> `inclusion_clauses (I1..In)`. Retain every duplicate row with `duplicate_of`.
3. **PRISMA 2020 Reconciliation**: Verify all 3 conservation equations deterministically via `toolkit.py check-prisma --screening /app/output/screening.jsonl`.
4. **Design-Specific RoB**: Select the matching instrument from `assets/rob_rubric.json`, attach a verbatim locator per domain, and state how bias affects synthesis certainty.
5. **Bounded Synthesis**: Vote-count or structured narrative only unless compatible raw effect/variance data justify pooling; never fabricate meta-analysis CI or dual human screening (`dual_human_screening: false`).
