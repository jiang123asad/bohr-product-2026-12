# Expected output for the synthetic knowledge-graph example

**SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER.**

`corpus-manifest.json` declares two independent synthetic papers with distinct
DOIs, titles and authors. `material.json` has two JATS paragraphs each:

- paper-1: activated carbon / adsorption / removal efficiency increases 60% ->
  85% at pH 7;
- paper-2: TiO2 / photocatalysis / removal efficiency decreases 85% -> 60% at
  pH 7.

The abbreviation `AC` expands as "Activated carbon" in paper-1 and "Aerogel
carbon" in paper-2, so it is a do-not-merge conflict.

Actual local output:

| Field | Value |
|---|---|
| `status` | `ok` |
| documents | 2 (distinct DOI/title/authors) |
| nodes | 21 |
| direct edges | 20 |
| inferred concept links | 2 |
| do-not-merge records | 4 (shared task/metric/condition concepts + `AC` conflict) |
| queries | 5, all `executed: true` |
| q1 | materials per paper |
| q2 | methods and metrics per paper |
| q3 | shared metric concept `removal efficiency`, scope caveat |
| q4 | outcomes: increase vs decrease |
| q5 | opposite directions for removal efficiency, no pooling |
| pages | all `null` (JATS paragraph ids, no PDF pages) |
| `validate.py` | exit 0, `ok: true`, 0 errors |

Why `ok`: two independent papers, nodes and direct edges with verbatim quotes,
concept links separated as inferred, merge/do-not-merge records, and five
executed queries. `ok` does not mean the papers agree; q5 explicitly retains the
direction conflict.

The shared metric label is a concept-level link only. It is not a claim that both
papers used the same sample, model instance, dataset or condition. The same
generic method/material term is treated the same way.

Run:

```bash
python scripts/run.py --input examples/mini_case.json --out /tmp/mini_kg --work /tmp/mini_kg_work
python scripts/validate.py --input examples/mini_case.json --result /tmp/mini_kg/result.json
```

Expected console: `OK -> ... (21 nodes, 20 edges, 5 queries)`.
