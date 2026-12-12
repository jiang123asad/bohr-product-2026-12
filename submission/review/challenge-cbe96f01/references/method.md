# Method — citation and fact check

## 1. Inputs and text types

References are loaded in this order:

1. inline `fulltext`/`full_text`/`body`/`content`;
2. `path`/`file`/`fulltext_path` (text, PDF with `pypdf`, DOCX zip XML);
3. `abstract`;
4. title only.

`text_type`:

| Condition | Type | Support allowed |
|---|---|---|
| file or inline fulltext | `full_text` | yes |
| abstract only | `abstract` | yes, labelled |
| title only | `title_only` | no |

A retracted reference (`retracted: true`) is never used as support.

## 2. Claims

If `manuscript.claims` exists, use it. Each claim may carry `citations` and a
manuscript `locator`.

Otherwise, segment the manuscript and keep every sentence containing a marker:

- `[1]`, `[1,3]`, `[2-4]`;
- `[@key]`;
- `(Author, 2020)`;
- `Author et al. (2020)`.

Markers are deduplicated per sentence, preserving order.

## 3. Marker resolution

Numeric markers use the reference's `index` (falling back to list position), not
the reference id. Key markers match `ref_id` or DOI. Author-year matches the first
author substring and year. Anything else is dangling.

## 4. Sentence search

For each reference with text:

```
for each paragraph:
    for each sentence:
        shared = claim_terms ∩ sentence_terms
        coverage = |shared| / |claim_terms|
        score = coverage + 0.15 if numeric match - 0.10 if numeric conflict
```

Claim terms include numbers; other terms are stemmed and stopword-filtered.
The best-scoring sentence is retained with its real locator.

## 5. Outcome and direction

- Outcome phrases: soil organic carbon, dissolved organic carbon, soil
  respiration, leaching, soil carbon.
- If the claim names an outcome and the sentence names a *different* outcome with
  no overlap, the passage is `outcome_mismatch` → `not_found`.
- Direction:
  - null cue ("no significant", "no change", "did not") → 0;
  - positive cue ("increase", "higher", "enhance") → +1;
  - negative cue ("decrease", "lower", "reduce") → -1;
  - both or none → unknown.
- A known claim direction and known sentence direction that differ, at coverage
  >= 0.35, produce `contradicted`.
- A numeric conflict at coverage >= 0.50 produces `contradicted`.

## 6. Status decision

```
missing ref           -> unverifiable / reference_missing
retracted             -> unverifiable / retracted_reference
no text/title only    -> unverifiable / no_text_available
outcome mismatch      -> not_found / outcome_mismatch
direction conflict    -> contradicted / direction_conflict
numeric conflict      -> contradicted / numeric_conflict
universal claim       -> partially_supported / scope_overreach
coverage >= 0.55      -> supported
coverage >= 0.30      -> partially_supported / partial_term_coverage
else                  -> not_found / no_supporting_passage
```

`supported`/`partially_supported`/`contradicted` always carry a verbatim quote and
a locator. `not_found` and `unverifiable` do not carry a support quote; they keep
`closest_quote`/`closest_locator` for audit.

## 7. Integrity

- Dangling: markers not resolved.
- Uncited: reference ids not used by any check.
- Duplicate: DOI groups; if no DOI, normalised title groups.
- Retracted: flagged from metadata.

References are never deleted or merged. Groups and lists are reported.

## 8. Confidence and scope

This package does not emit a numeric confidence for a citation status; the status
itself is categorical. `coverage`, `basis` and `reason` are the evidence for the
status. `unverifiable` is not a negative finding.

Checks are limited to the supplied manuscript and references. No live search,
no full-text retrieval, no plagiarism check.

## 9. Determinism

References follow input order; claims follow input order; checks follow claim and
citation order. Sentence selection is deterministic (score, then first). Only
`change_records[].at` varies.
