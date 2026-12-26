# Failure Modes and Boundary Guards (`ai-53cb5f80` v2.0)

| Situation | Deterministic Behavior |
|---|---|
| Missing or corrupt `case.json` | `status: error`; path recorded in `missing` and `uncertainties`; zero fabricated output. |
| No candidate list and no `.docx` highlight/inline anchors | `status: empty`; zero fabricated candidates. |
| `.docx` with yellow highlights (`<w:highlight w:val="yellow"/>`) split across multiple XML `<w:r>` runs | Coalesced into a single candidate span with exact paragraph/character locator and `-2..+2` paragraph context. |
| Multiple surface patterns inside one candidate span | Combined into `observed_features` on **one** row; never emits duplicate `candidate_id` rows. |
| Enrichment supplies `optional` / `author_choice` or unknown `candidate_id` | Rejected by `--enrich` guard; warning recorded in `uncertainties`; strict binary baseline preserved. |
| Enrichment marks an author-locked candidate as `应修改` | Overridden to `应保留` (`keep`) by the lock guard and logged in `uncertainties`. |
| Enrichment includes a rewritten manuscript snippet in `handling_direction` | Rewrite snippet stripped; non-rewriting invariant enforced (`rewritten_text: null`). |
