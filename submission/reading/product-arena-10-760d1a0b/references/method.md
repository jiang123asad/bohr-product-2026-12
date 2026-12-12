# Method: entity extraction, aliases and queries

## 1. Document and metadata resolution

Manifest sources:

1. `corpus-manifest.json` in `/input`;
2. `manifest.json` as fallback;
3. `case.documents` if no manifest.

Per-paper fields: `source_id`, `doi`, `title`, `authors`, `year`, `license`,
`version`, `path`, `sha256`.

Material sources, in order:

1. `material.json`;
2. `primary-material.json` + `secondary-material.json` (both merged);
3. `case.documents` with inline paragraphs.

Material shapes:

```json
{"documents": [{"source_id": "paper-1", "paragraphs": [...]}]}
[{"source_id": "paper-1", "paragraphs": [...]}]
{"paper-1": [{"paragraph_id": "p-001", "text": "..."}], "paper-2": [...]}
[{"paragraph_id": "p-001", "text": "...", "source_id": "paper-1"}]
```

A material doc is matched to a manifest entry by `source_id`, then by order. If
no manifest exists, case metadata applies to the first paper only. A later paper
gets a generated id (`paper-2`) and null metadata; the root DOI/title/authors
are never copied.

**Scope rule:** root metadata belongs to the first paper only. This is enforced
by matching, not by fallback.

## 2. Paragraphs and locators

Paragraph id priority: supplied `paragraph_id`/`id`, else `pNNN`. `page` is
always `null`; `page_note` states that the package has JATS paragraph ids and no
original PDF pages. `synthetic_paragraph_id` is true when an id had to be
generated; it is not a PDF page claim.

`char_span` is the character span of the matched entity/sentence inside the
paragraph text.

## 3. Entities

| Type | Rules |
|---|---|
| paper | one per source; metadata evidence (`paragraph_id: manifest`) |
| researcher | manifest author names; global node by exact normalized name; source ids accumulate |
| material | `MATERIAL_RE` lexicon + `X was used` pattern |
| method | `METHODS` lexicon with word boundaries |
| task | `TASKS` lexicon |
| metric | `METRICS` lexicon |
| condition | `pH N`, number + `%|°C|mg/L|mM|µM|nM|min|h|s` |
| conclusion | sentence containing increase/decrease/no significant/... |

Node id: `<type>:<source_id>:<slug>`. Concept id:
`concept:<type>:<slug>`. Each node has aliases and an evidence list. A generic
method/material term is a concept; the node remains per-paper.

## 4. Direct edges

Only same-sentence co-occurrence:

| Relation | Source -> target |
|---|---|
| authored | researcher -> paper |
| studies | paper -> material |
| uses_method | material -> method |
| measures | material -> metric |
| has_condition | material -> condition |
| reports | material -> conclusion |
| reported_as | metric -> conclusion |

Each edge stores `source_id`, `paragraph_id`, quote, char span,
`evidence_strength: direct`, `inferred: false`, direction string. Edges are
deduplicated by (source, target, relation, source, paragraph).

No cross-sentence edge is direct. No review statement is promoted to a direct
finding. `inferred_edges` holds cross-paper `same_concept` links with
`inferred: true`, both source ids and a do-not-merge caveat.

## 5. Aliases and merging

Concept groups by `concept_id`. For each:

- identical normalized labels across papers -> `merged_concept`, basis
  "identical normalized label", confidence 0.9;
- one paper -> `single_paper`;
- multiple labels (acronym expansion) -> basis "alias expansion", confidence 0.7.

`do_not_merge` is added for every multi-paper concept:

> same generic concept label does not imply the same physical sample, model
> instance, dataset or experimental condition

Acronyms:

- regex `Full Name (ABC)` per paragraph;
- same expansion in both papers -> `merged_alias`;
- different expansions for the same abbreviation -> `do_not_merge` conflict;
- an abbreviation is never merged globally without an expansion.

Nodes are not physically collapsed across papers. The concept id is an index,
not an instance identity.

## 6. Queries

| ID | Question | Implementation |
|---|---|---|
| q1 | materials per paper | filter nodes by type/source |
| q2 | methods and metrics per paper | filter nodes by type/source |
| q3 | shared concepts across papers | group concept_id, sources > 1 |
| q4 | outcomes and direction per paper | conclusion nodes, direction regex |
| q5 | opposite directions for the same metric concept | group conclusion directions |

Each query has `executed: true`, results, evidence and `unresolved` (empty
message when there are no rows). Results are not fabricated. Queries are
in-memory; no Cypher/graph database is claimed.

## 7. Status

| Condition | Status |
|---|---|
| no material documents | `partial` |
| one paper | `partial` |
| no nodes | `partial` |
| no direct edges | `partial` |
| two papers + nodes + edges + >=3 queries | `ok` |

`ok` means the graph was built with evidence; it does not mean the papers agree,
nor that shared concept labels are the same instance.

## 8. Boundary cases

- **Root metadata only:** first paper gets it; second does not.
- **Same DOI/title in both docs:** validator flags possible copied metadata.
- **Missing paragraph id:** generated `pNNN`, flagged synthetic; page remains
  null.
- **Pronouns/demonstratives:** `unresolved_coref`; no forced entity.
- **Same acronym, different expansion:** do-not-merge conflict.
- **Same method name, different dataset:** concept link only; separate instance.
- **Cross-paper numeric comparison:** not created. q5 only reports opposite
  directions; no pooled value.
- **No query result:** `unresolved`; no invented row.
- **Images/supplements absent:** not mined; no values inferred.
- **Inline formulas linearized:** use `secondary-publisher.xml` to check; do not
  reconstruct from linear text.
