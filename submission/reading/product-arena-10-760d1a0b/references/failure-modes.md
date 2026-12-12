# Failure modes

## Missing / one paper

| Situation | Action |
|---|---|
| No `material.json`/primary/secondary | try case documents; no fabricated paragraphs |
| One paper only | `partial`; cross-paper queries empty with `unresolved` |
| Material doc without source_id | mapped by manifest order; if no manifest, `paper-N` |
| Root DOI/title/authors only | first paper only; second gets null, never copied |
| Same DOI/title in both docs | validator flags possible metadata copying |
| Duplicate material files | dedupe by source_id; first complete copy wins |
| Missing DOI/authors/year/license | null + uncertainty; no invention |

## Paragraph / locator problems

| Situation | Action |
|---|---|
| Missing paragraph_id | generate `pNNN`, `synthetic_paragraph_id: true` |
| No PDF pages in package | `page: null` everywhere; `page_note` explains |
| Self-built page 1 | never called original PDF page |
| Paragraph text empty | skipped |
| Inline formula linearized | use `secondary-publisher.xml`; do not reconstruct numbers |
| Images/supplement/underlying data absent | not mined; no inferred values |
| Pronoun/demonstrative without antecedent | `unresolved_coref`; no forced entity |

## Entity / relation problems

| Situation | Action |
|---|---|
| Entity not in lexicon | may be missed; no commonsense filler |
| Same entity different wording | concept slug may differ; record alias/merge where exact |
| Material term is a pollutant (dye) | still a material node; type is broad |
| Method mentioned in a review sentence | direct edge if same sentence; evidence_strength direct, but reviewer should check attribution |
| Relation across sentences | not a direct edge; no inferred edge except concept links |
| Co-occurrence without a verb | no relation (only same-sentence type edges) |
| Same generic method/material across papers | concept link only; separate instances |
| Same acronym different expansion | `do_not_merge` conflict |
| Same acronym same expansion | `merged_alias` |
| Name collision (same person name) | global researcher merge only on exact name; may still be different people; reviewer checks |

## Query problems

| Situation | Action |
|---|---|
| No materials | q1 rows empty + `unresolved` |
| No methods/metrics | q2 empty + `unresolved` |
| No shared concept | q3 empty + `unresolved` |
| No conclusion | q4 empty + `unresolved` |
| No direction conflict | q5 empty + `unresolved` |
| Query error | would be recorded; no fabricated result |
| User asks for Cypher/Neo4j | in-memory only; no DB claim |

## Merge / do-not-merge

| Situation | Action |
|---|---|
| Identical label across papers | `merged_concept`; `do_not_merge` note about instances |
| Different labels, same concept | only if acronym expansion matches; otherwise separate |
| Different expansion for one abbreviation | `do_not_merge` with expansions/sources |
| Same generic term, different dataset/sample/condition | never merge instances; concept link is not a result merge |
| Conflicting directions | q5 reports conflict; no pooled conclusion |
| Merge requested by agent | not implemented; only rule-based merge log |

## Status / validation

| Situation | Action |
|---|---|
| < 2 papers | `partial` |
| No nodes/direct edges | `partial` |
| < 3 queries | validator error if status ok |
| `page` non-null | validator error |
| Quote not verbatim | validator error; fix extraction, not quote |
| Metadata copied to second paper | validator error |
| Counts mismatch | regenerate; never hand-edit result.json |
| Graph JSON invalid | regenerate |

## Scientific honesty

- Concept-level sharing is not the same sample/model/dataset/condition.
- Co-occurrence is not causation.
- A direction conflict is retained, not averaged.
- Missing images/supplements/underlying data are not inferred.
- No PDF page number is fabricated.
- `ok` means the graph was built with evidence, not that the papers agree.
