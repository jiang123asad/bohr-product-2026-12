# Literature Screening, Deduplication & Explainable Ranking Reference (v5.0)

1. **5-Facet Relevance Rubric**: Judge object, population, method, outcome, and time from full title/abstract/text — never promote on title keywords alone.
2. **Conservative Version Merging**: Merge on exact DOI/arXiv/PMID or near-identical title+first-author+year; published > preprint; retain duplicate rows with `duplicate_of` and `exclude/duplicate_version`.
3. **Conflict Arbitration**: Record all reviewer opinion disagreements explicitly in `conflicts` with verbatim resolving evidence (or escalate to `maybe/conflict`).
4. **Deterministic 6-Factor Ranking & Tie Groups**: Primary key `keep > maybe > exclude`, secondary key 6-factor weighted score computed via `toolkit.py rank-screen`, explicit `tie_group` IDs `T01..Tk`.
