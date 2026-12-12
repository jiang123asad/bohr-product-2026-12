---
name: two-paper-evidence-graph
description: >-
  Build an evidence-bound knowledge graph from two independent papers, preserving
  per-paper source_id and JATS paragraph_id (never inventing PDF page numbers),
  recording alias merges and do-not-merge conflicts, and executing at least three
  queries with evidence. Use for 文献知识图谱, 实体关系抽取, 别名归一, 证据绑定,
  knowledge graph, entity alignment, graph queries.
---

# Two-paper evidence-bound knowledge graph

Extracts paper, researcher, material, method, task, metric, condition and
conclusion nodes from two independent papers, binds every direct edge to a
sentence in a specific paragraph, records concept-level merges versus
do-not-merge conflicts, and runs real in-memory queries.

## When to use

- A case supplies `corpus-manifest.json` plus `material.json` /
  `primary-material.json` / `secondary-material.json` for two papers.
- You need nodes/edges with per-paper source ids and paragraph ids.
- You need alias/merge decisions and do-not-merge conflicts.
- You need at least three executed queries with evidence.

Do not use for: full ontology construction, cross-database entity resolution,
PDF page reconstruction, image/supplement mining, or pooling results across
conditions.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/corpus-manifest.json` | preferred | per-paper `source_id`, DOI, title, authors, year, license, source hash, path |
| `/input/material.json` | preferred | two papers' paragraph index |
| `/input/primary-material.json` | optional | original paper |
| `/input/secondary-material.json` | optional | new paper |
| `/input/case.json` | usually | case id, `documents`, `output_contract` |
| `/input/task.md` | optional | scope |

Material shapes:

```json
{"documents": [{"source_id": "paper-1", "paragraphs": [
  {"paragraph_id": "p-001", "text": "..."}]}]}
```

or a list of paragraph objects with `source_id`/`paper_id`, or a dict mapping
source ids to paragraph lists. JATS `paragraph_id` is preserved.

**Metadata scope:** root DOI/title/authors in a manifest belong to the first
paper only. They are never copied to the second paper. Each paper gets its own
manifest entry; missing metadata stays null.

**No PDF pages:** `page` is always `null`; `page_note` says the locator is a JATS
paragraph id. A self-built page 1 is never called the original PDF page.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | documents, nodes, edges, inferred edges, aliases, merge log, queries |
| `graph.json` | nodes/edges/inferred/aliases/merge log |
| `nodes.csv` | node id/type/label/concept/source/aliases |
| `edges.csv` | edge id/source/target/relation/source/paragraph/quote |
| `aliases.json` | alias groups + merge/do-not-merge decisions |
| `queries.json` | >= 3 executed queries with results/evidence |
| `report.md` | readable graph report |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill

python "$SKILL_DIR/scripts/run.py" --input /input --task /input/task.md \
  --out /app/output --work /app/work

python "$SKILL_DIR/scripts/validate.py" --input /input \
  --result /app/output/result.json --report /app/output/validation.json
```

One deterministic run. Queries are executed in memory; no graph database is
required.

## Method

### 1. Documents

- Manifest `documents` is authoritative for `source_id`, DOI, title, authors,
  year, license, version, path, sha256.
- Material docs are matched by `source_id`, then by order; a material doc without
  an id maps to the manifest entry at the same position.
- If no manifest, the case metadata applies to the first paper only; later
  papers get a generated id and null metadata.
- Duplicate source documents are deduplicated by source_id.
- Source hash is checked when a path and declared sha256 are available;
  `sha256_verified` records the result.

### 2. Paragraphs and evidence

Paragraphs preserve `paragraph_id` (JATS), `text`, `page: null`, and a flag
`synthetic_paragraph_id` if no id was supplied. Evidence:

```json
{"source_id": "paper-1", "paragraph_id": "p-002", "page": null,
 "page_note": "JATS paragraph id; no original PDF page in this package",
 "quote": "Activated carbon removal efficiency increased ...", "char_span": [0, 82]}
```

Metadata evidence (paper/researcher) uses `paragraph_id: "manifest"` and is
marked as metadata, not a sentence.

### 3. Entities

| Type | Extraction |
|---|---|
| paper | one per source, metadata evidence |
| researcher | manifest author names; global by exact normalized name, source ids recorded |
| material | lexicon (activated carbon, TiO2, graphene, dyes, ...) + `X was used` |
| method | lexicon (adsorption, photocatalysis, XRD, ...) |
| task | removal, degradation, prediction, classification, ... |
| metric | removal efficiency, RMSE, accuracy, surface area, ... |
| condition | `pH 7`, `60%`, `25 °C`, `10 mg/L`, `30 min` |
| conclusion | sentence with increase/decrease/no significant/... |

Each node gets `concept_id = concept:<type>:<slug>`, per-paper `node_id =
<type>:<source_id>:<slug>`, aliases and evidence list. The concept id is a
concept-level key, not a claim that instances are the same.

### 4. Edges

Only direct, same-sentence co-occurrence:

| Relation | Direction |
|---|---|
| authored | researcher -> paper |
| studies | paper -> material |
| uses_method | material -> method |
| measures | material -> metric |
| has_condition | material -> condition |
| reports | material -> conclusion |
| reported_as | metric -> conclusion |

Every edge has source_id, paragraph_id, quote, char_span and
`evidence_strength: direct`, `inferred: false`. No cross-sentence or
cross-paper relation is put in `edges`.

`inferred_edges` contains concept-level `same_concept` links across papers. They
are tagged `inferred: true`, list both source ids and carry a
`do_not_merge` note: same concept label does not mean the same sample/model/
dataset/condition.

### 5. Aliases and merges

- Concept groups by `concept_id`.
- Exact normalized labels across papers -> `merged_concept`, basis "identical
  normalized label", confidence 0.9, with `do_not_merge` note.
- Acronym definitions `Full Name (ABC)` are collected per paper. Same expansion
  across papers -> `merged_alias`; different expansions -> `do_not_merge`
  conflict; never merge the abbreviation blindly.
- Each `merge_log` entry has concept, labels, sources, decision, basis,
  confidence.
- `do_not_merge` lists concept-level and acronym conflicts.

Nodes are never physically collapsed across papers; a shared concept is a link,
not a merged instance.

### 6. Queries

Five in-memory queries are executed (at least three required):

1. materials per paper;
2. methods and metrics per paper;
3. shared concepts across papers, with scope caveat;
4. outcomes/directions per paper;
5. opposite directions for the same metric concept (explicit comparison only).

Each query records `executed: true`, result rows, node/edge ids, evidence and
`unresolved` when empty. No Cypher engine is claimed.

## Status

| Condition | Status |
|---|---|
| no document material | `partial` (or `empty` if none) |
| one paper | `partial` |
| no nodes or no direct edges | `partial` |
| two papers + nodes + edges + >=3 queries | `ok` |

`ok` does not mean the papers agree or that shared concepts are the same
instance.

## Failure handling

| Situation | Action |
|---|---|
| No material.json | try primary/secondary, then case documents; no fabricated paragraphs |
| One paper only | `partial`; cross-paper query empty/unresolved |
| Root metadata only | apply to first paper; second gets null; no copying |
| Missing DOI/authors | null + uncertainty |
| Hash mismatch | record `sha256_verified: false`; no silent pass |
| No paragraph id | generate `pNNN`, mark `synthetic_paragraph_id`, page null |
| Pronoun without antecedent | `unresolved_coref`; no forced entity |
| Same abbreviation different expansion | `do_not_merge`; separate nodes |
| Same generic method/material | concept link only; separate instances |
| Query no result | `unresolved`; no fabricated row |
| Image/supplement data absent | not mined; no inferred values |
| Inline formula linearized | use `secondary-publisher.xml` for checking; do not reconstruct |

## Limits

- Lexicon/co-occurrence extraction, not a trained relation extractor.
- No PDF pages; JATS paragraph ids only.
- No image pixels, supplement, or underlying data.
- Concept merge by label/acronym is conservative but not ontology-grade.
- In-memory queries, not a graph database/Cypher.
- No causal inference from co-occurrence; only direct relations.
- Two-paper scope; incremental updates would need stable ids.

## Minimal example

`examples/mini_case.json` + `corpus-manifest.json` + `material.json` are labelled
**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER**. Two papers: activated carbon /
adsorption / removal efficiency increase; TiO2 / photocatalysis / removal
efficiency decrease. The abbreviation `AC` expands differently (activated carbon
vs aerogel carbon), so it is a do-not-merge conflict.

Actual expected: 2 documents, 21 nodes, 20 direct edges, 2 inferred concept
links, 4 do-not-merge records, 5 executed queries, `status: ok`, validator exit
0. See `examples/expected.md`.

```bash
python "$SKILL_DIR/scripts/run.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --out /tmp/mini_kg --work /tmp/mini_kg_work
python "$SKILL_DIR/scripts/validate.py" --input "$SKILL_DIR/examples/mini_case.json" \
  --result /tmp/mini_kg/result.json
```

## Files

```
SKILL.md
scripts/run.py                 documents, entities, edges, aliases, queries, artifacts
scripts/validate.py            node/edge/evidence/query/metadata checks
scripts/selftest.py            two-paper + one-paper + empty test
scripts/reading_common.py      shared IO/validation helpers
references/method.md           extraction, merge and query rules
references/output-contract.md  schema and invariants
references/failure-modes.md    missing paper, merge conflicts, no-result queries
examples/mini_case.json        synthetic case
examples/corpus-manifest.json  synthetic manifest
examples/material.json         synthetic paragraphs
examples/expected.md           expected synthetic output
```

Version 1.0.0. Python 3.10+; standard library only.
