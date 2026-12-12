# Method: comparison matrix and cautious synthesis

## 1. Documents

Sources, in order:

1. `comparison-workorder.json` keys `documents`, `papers`, `corpus`, `sources`,
   `files`, `materials`, `inputs`.
2. `corpus-manifest.json` / `manifest.json` document lists.
3. All PDFs/text/Markdown under `/input` (excluding task/readme/submission and
   workorder files).

Each document may be:

- a path string;
- an object with `path`/`file`/`pdf`/`local_path`;
- an object with inline `text` or `paragraphs`;
- a JSON file whose object has `paragraphs`, `materials` or `text`.

`source_document_id` resolution: workorder `source_document_id`/`document_id`/
`id`/`paper_id`; else the document object's `source_document_id`/DOI; else
`doc-NN`. It is never derived from the title.

`paragraph_id`: preserved from JSON (`paragraph_id` or `id`); otherwise
`P001...` in reading order. Page and bbox are retained when available. PDF
paragraphs are text blocks, not sentence-level paragraphs; this is stated in the
output.

## 2. Fields

Defaults, always present:

```
question, population_material, material, method, sample_size, task, metric,
units, outcome, effect, limitations, pollutant, budget
```

A workorder list adds fields but does not remove defaults, so comparability
always has task/metric/units/material/pollutant/budget.

Keywords per field are in `FIELD_KEYWORDS`. A sentence scores:

- +1 per keyword occurrence (only presence, not count);
- +2 if the field is sample_size/metric/effect and a number occurs;
- +1 if the field is metric/units and a unit occurs.

Highest score wins; ties go to the earlier sentence. Score 0 -> unreported.

`value`:

- sample_size/metric/effect: first numeric token, or metric keyword for metric;
- otherwise the sentence, truncated to 400 chars.

The `quote` is the full sentence (not the truncated value), so the value can be
checked in context. `char_span` is relative to the paragraph.

## 3. Overrides

`case.matrix_overrides`, `case.overrides`, `case.cells`, or
`/app/work/matrix_overrides.json`.

Each cell must include `quote` and `paragraph_id`. Acceptance checks:

1. document id exists;
2. field exists in the matrix;
3. paragraph id exists in that document;
4. normalized quote is a substring of the paragraph text.

Accepted cells get `status: reported_by_agent`, `method: agent_override`,
confidence default 0.95. Rejected cells are listed with a reason and do not
change the matrix. This prevents an agent from inserting a value that is not in
the source.

## 4. Comparability

Dimensions default to:

```
task, metric, units, material, pollutant, budget
```

Per pair and dimension:

| State | Test |
|---|---|
| `same` | normalized strings equal |
| `compatible` | one normalized string contains the other |
| `different` | both non-empty, neither same nor compatible |
| `unknown` | either empty |

Normalization: lowercase, collapse whitespace, strip. No stemming, no ontology
mapping, no unit conversion.

A pair is `comparable` when:

- every core dimension (task, metric, units, material) is `same`/`compatible`;
- pollutant and budget are not `different` (unknown is allowed but recorded).

Otherwise `not_comparable`, or `partial` if no dimension is `different` but a
core dimension is unknown. `reasons` lists the differing values.

Groups: signature `(task, metric, units, material)`; groups with >= 2 documents
are reported as `comparable_groups`. Grouping is a convenience, not a claim that
the effect sizes are poolable.

## 5. Agreements and conflicts

Direction is read from the outcome quote plus the effect quote:

| Pattern | Direction |
|---|---|
| increase, higher, improve, promote, enhance, greater, rise | +1 |
| decrease, lower, reduce, inhibit, suppress, decline, less, drop | -1 |
| no significant, not significant, unchanged, no change, comparable | 0 |
| both positive and negative | 0 (`mixed`) |
| neither | `null` (`unclear`) |

Documents are grouped by normalized metric. State:

- `agreement`: all readable directions are the same non-null sign;
- `conflict`: more than one sign among readable directions;
- `single_document`: fewer than two documents;
- `unclear`: no readable direction.

A conflict is a finding, not an error. The output does not pick a winner.

## 6. Synthesis policy

`comparability.pooling` is `not_attempted`. The reason is recorded:
effect definitions, baselines and uncertainty are not harmonized, and unlike
datasets/dyes/materials are never pooled. Even a comparable group does not
trigger a pooled estimate; only the existence of the group is reported.

Inferences are generated for:

1. each conflict: "documents disagree; may be associated with <differing
   dimensions>" with confidence 0.45 and a caveat that it is a hypothesis;
2. each comparable group: "N comparable groups exist; pooling still not
   attempted" with confidence 0.5.

Each inference has `inference: true`, `based_on` (document + field), confidence
and caveat. `source_findings` is a separate list of quoted cells; no inference is
in that list.

## 7. Coverage

```json
{"documents_supplied": 2, "documents_parsed": 2, "full_text_documents": 2,
 "fields": 13, "reported_cells": 20, "total_cells": 26, "cell_coverage": 0.769,
 "reported_by_field": {"question": 2, ...},
 "comparability_dimensions": ["task", "metric", "units", "material", "pollutant", "budget"],
 "comparable_pairs": 1, "total_pairs": 1,
 "selection_limit": "Only the documents supplied ... not a systematic search ...",
 "not_pooled": "No datasets, dyes, materials or metrics were pooled ..."}
```

`cell_coverage` is reported cells / total cells. Unreported is `null` and counts
as missing, not as a negative result.

## 8. Status

| Condition | Status |
|---|---|
| no documents | `empty` |
| one document | `partial` |
| core fields missing for all docs | `partial` |
| >= 2 docs and matrix built | `ok` |

A single-document run still produces a matrix and evidence cards, but the
summary says it is a single-paper summary and comparability/synthesis are not
applicable.

## 9. Boundary cases

- **Same paper supplied twice under different ids:** paths are deduplicated; the
  first id wins and the duplicate is not counted. If ids differ but paths differ
  (e.g. preprint + published), both are kept; the reviewer must decide.
- **One paper, two conditions:** conditions are not separate documents unless
  the workorder declares them; do not treat arms as independent papers.
- **Different dyes on the same material:** pollutant differs -> not comparable;
  no pooling.
- **Same metric name, different definition:** string comparison says same; the
  reviewer must inspect the quote. This is a declared limitation.
- **Effect reported only as a figure:** no numeric cell; unreported, not
  extracted from pixels.
- **Conflicting directions with no reported condition differences:** inference
  says "unreported differences", low confidence; no causal claim.
