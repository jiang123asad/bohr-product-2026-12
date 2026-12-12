# Two-paper evidence graph

Build a knowledge graph from two independent papers with per-paper `source_id`,
JATS `paragraph_id`, exact quotes, alias/merge records, do-not-merge conflicts
and at least three executed queries. No PDF page numbers are invented.

Submission for `product-arena-10-760d1a0b` (Bohr Product 2026-12, knowledge graphs).

## Quick start

```bash
python scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python scripts/validate.py --input /input --result /app/output/result.json --report /app/output/validation.json
```

Requirements: Python 3.10+; standard library only.

## What it does

1. Reads `corpus-manifest.json` for per-paper DOI/title/authors/year/license/hash
   and `material.json` / `primary-material.json` / `secondary-material.json` for
   paragraphs.
2. Preserves JATS paragraph ids; `page` is always `null` with a note that no
   original PDF page is available.
3. Extracts paper, researcher, material, method, task, metric, condition and
   conclusion nodes; every node has a per-paper id and a concept id.
4. Adds only direct same-sentence relations (`authored`, `studies`,
   `uses_method`, `measures`, `has_condition`, `reports`, `reported_as`) with
   quote + paragraph + source. Cross-paper concept links are separate
   `inferred_edges`.
5. Records merges by identical label / same acronym expansion; records
   do-not-merge for different expansions and for generic concepts that are not
   the same sample/model/dataset/condition.
6. Executes five in-memory queries (materials, methods/metrics, shared concepts,
   outcomes, direction conflicts), each with results and evidence.
7. Exports `result.json`, `graph.json`, `nodes.csv`, `edges.csv`, `aliases.json`,
   `queries.json`, `report.md`.

## Status rules

- `partial`: fewer than two papers, no nodes, no direct edges.
- `ok`: two papers, nodes, direct edges, >= 3 executed queries.
- `ok` does not mean the papers agree or that shared concepts are the same
  instance.

## Files

| Path | Role |
|---|---|
| `SKILL.md` | triggers, inputs, method, queries, limits |
| `scripts/run.py` | documents, entities, edges, aliases, queries, artifacts |
| `scripts/validate.py` | node/edge/evidence/query/metadata checks |
| `scripts/selftest.py` | two-paper + one-paper + empty test |
| `scripts/reading_common.py` | shared IO/validation helpers |
| `references/method.md` | extraction/merge/query rules |
| `references/output-contract.md` | schema |
| `references/failure-modes.md` | missing paper, merge conflicts, no-result queries |
| `examples/mini_case.json` | synthetic case |
| `examples/corpus-manifest.json` | synthetic manifest |
| `examples/material.json` | synthetic paragraphs |
| `examples/expected.md` | expected synthetic output |

## Self-check

```bash
python scripts/selftest.py
```

Expected: `SELF-TEST PASS`. Two synthetic papers have distinct DOIs/titles and
JATS ids. The test checks 2 documents, material/method/metric/conclusion nodes,
researcher nodes, direct `uses_method`/`measures` edges, null pages, inferred
concept links, the `AC` expansion do-not-merge, five executed queries, validator
exit 0, a one-paper `partial` branch and an empty `partial` branch.

## Limits

- Lexicon/co-occurrence extraction, not a trained relation extractor.
- No PDF pages; JATS paragraph ids only.
- No image pixels, supplements or underlying data.
- Concept merge is label/acronym-based, not ontology-grade.
- In-memory queries, not Cypher/graph database.
- Two-paper scope; no incremental update API.

## Maintenance

Version 1.0.0. Add entity patterns in `MATERIAL_RE` / `METHODS` / `METRICS`,
relations in `RELATIONS`, queries in `run_queries`; rerun `selftest.py`.

No credentials, no network, no author-specific files.
