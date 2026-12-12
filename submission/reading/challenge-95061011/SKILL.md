---
name: multi-paper-comparison-matrix
description: >-
  Build a source-anchored comparison matrix across research papers and synthesize
  only what the evidence supports. Use when a task supplies a comparison
  workorder and a corpus of papers and asks for a common-field matrix,
  agreements/conflicts, comparability checks, or a cross-paper synthesis.
  Triggers: 多篇文献对比, 综合矩阵, 文献综述, 一致与冲突, 可比性,
  evidence synthesis, comparison matrix, cross-paper synthesis.
---

# Multi-paper comparison matrix

Compares papers field by field, keeps every cell tied to an exact
`source_document_id` + `paragraph_id` + quote, tests whether task, metric,
units, material, pollutant and budget are comparable, and refuses to pool
unlike datasets or dyes. Source findings and synthesis inference are separate
arrays.

## When to use

- A `comparison-workorder.json` (or a task) supplies two or more papers and asks
  for a comparison table or synthesis.
- You need to know whether papers agree, conflict, or simply cannot be compared.
- You need a review matrix with quotable evidence per cell.
- You need to keep "what the paper says" distinct from "what the reviewer
  infers".

Do not use for: a single-paper summary presented as a review, meta-analysis with
harmonized effect sizes (not implemented), or ranking papers by quality (no
quality appraisal instrument is supplied).

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/comparison-workorder.json` | usually | case id, question, `documents`/`papers`/`corpus`, optional `fields`, `comparability_dimensions`, `matrix_overrides`, `output_contract` |
| `/input/*.pdf`, `*.md`, `*.txt`, `*.json` | yes | corpus documents |
| `/input/corpus-manifest.json` | optional | DOI/authors/path/license metadata |
| `/input/task.md` | optional | question and scope |
| `/app/work/matrix_overrides.json` | optional | agent-confirmed cells |

Workorder documents can be:

```json
{"source_document_id": "D1", "title": "...", "doi": "...", "path": "papers/d1.pdf"}
{"source_document_id": "D1", "title": "...", "paragraphs": [
  {"paragraph_id": "P001", "text": "...", "page": 1}]}
```

If no document list is declared, all PDFs/text under `/input` are used. JSON
corpus records with `paragraphs` are accepted without a path.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | documents, matrix, comparability pairs/groups, agreements, conflicts, inferences, coverage |
| `comparison-matrix.csv` | one row per field; one value/unit/paragraph column per document |
| `comparison-matrix.md` | readable matrix + comparability + agreements/conflicts |
| `evidence-cards.md` | per-document cards with quotes and locators |
| `comparability.json` | every pair and dimension state |
| `coverage.json` | supplied/parsed documents, reported cells, selection limit |
| `synthesis.md` | source findings, inferences, coverage limits |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill

# 1. build matrix and comparability
python "$SKILL_DIR/scripts/run.py" --input /input --task /input/task.md \
  --out /app/output --work /app/work --stage prepare

# 2. inspect cells; optionally write /app/work/matrix_overrides.json

# 3. finalize (same computation, overrides applied)
python "$SKILL_DIR/scripts/run.py" --input /input --task /input/task.md \
  --out /app/output --work /app/work --stage finalize

# 4. validate
python "$SKILL_DIR/scripts/validate.py" --input /input \
  --result /app/output/result.json --report /app/output/validation.json
```

`prepare` and `finalize` are the same deterministic build; `prepare` is for
inspection before overrides, `finalize` for delivery. Running either twice gives
the same result for the same inputs.

### Override schema

```json
{
  "D1": {
    "task": {"value": "adsorption", "quote": "We investigate adsorption of methylene blue using activated carbon.", "paragraph_id": "P001"},
    "metric": {"value": "removal efficiency", "unit": "%", "quote": "Removal efficiency increased from 60% to 85% (p = 0.02).", "paragraph_id": "P002"}
  }
}
```

Every override needs a `quote` that occurs verbatim in the declared paragraph.
Overrides without a quote, with an unknown document/field, or with a quote not
found are rejected and listed in `overrides_rejected`; they are never silently
applied.

## Method

### 1. Documents and paragraph ids

- PDF: PyMuPDF/pypdf/pdftotext text blocks in reading order; paragraph id
  `P001...`; page + bbox retained.
- JSON: existing `paragraph_id` preserved; missing ids assigned `P001...`.
- Markdown/text: blank-line paragraphs; page 1, no bbox.
- `source_document_id` comes from the workorder object, then the document's own
  id/DOI, then `doc-01`. The id is never derived from title text.
- Duplicate paths are removed; duplicate ids are an error.

### 2. Field extraction

Default fields: question, population/material, material, method, sample size,
task, metric, units, outcome, effect, limitations, pollutant, budget. A
workorder can add fields; defaults are still appended so comparability always
has its core dimensions.

For each document x field, sentences are scored by keyword hits, plus a bonus
for a number (sample size/effect) or unit (metric/units). The highest-scoring
sentence becomes the cell:

```json
{"value": "...", "unit": "%", "quote": "...", "source_document_id": "D1",
 "paragraph_id": "P002", "page": 2, "bbox": [..], "char_span": [0, 48],
 "status": "reported", "confidence": 0.7, "method": "keyword_sentence_match"}
```

No match: `value: null`, `status: "unreported"`, `quote: null`, and the field is
counted in `coverage.reported_by_field`. Unreported is not zero.

For sample size/metric/effect, `value` prefers the first numeric token; for
metric it prefers the matched metric name. The quote is always the full source
sentence, so a reviewer can check the extracted value in context.

### 3. Comparability

Dimensions default to task, metric, units, material, pollutant, budget. For
each document pair and dimension:

| State | Meaning |
|---|---|
| `same` | normalized values identical |
| `compatible` | one value is a substring of the other |
| `different` | both present and not compatible |
| `unknown` | one or both unreported |

A pair is `comparable` only if all core dimensions (task, metric, units,
material) are `same`/`compatible`, and neither pollutant nor budget is
`different`. Otherwise it is `not_comparable` (or `partial` when no dimension is
different but a core dimension is unknown). `reasons` records the conflicting
values. Comparable groups are signature groups of
`(task, metric, units, material)`.

Normalization is case/whitespace folding only. It is deliberately conservative:
"removal efficiency" and "degradation efficiency" are different; `%` and
`mg/L` are different. No unit conversion is performed in the matrix.

### 4. Agreements and conflicts

Direction is read from the outcome and effect quotes:

- positive: increase, higher, improve, promote, enhance, greater, rise;
- negative: decrease, lower, reduce, inhibit, suppress, decline, less, drop;
- none: no significant, not significant, unchanged, no change, comparable;
- both/neither: mixed/unclear.

Documents are grouped by metric value. `agreement` = one direction; `conflict` =
more than one direction; `single_document` = only one doc with a direction;
`unclear` = none. Conflicts are retained, not averaged away.

**No quantitative pooling is performed.** `comparability.pooling` is
`not_attempted` with the reason that effect definitions and uncertainty are not
harmonized. Even when a comparable group exists, the output only states that a
group exists; it does not compute a pooled effect.

### 5. Source findings vs inference

`source_findings` contains only cells with a quote, document id and paragraph
id. `synthesis_inferences` contains statements that go beyond one cell; each has:

```json
{"statement": "...", "inference": true,
 "based_on": [{"document": "D1", "field": "outcome"}],
 "confidence": 0.45,
 "caveat": "Attribution is a hypothesis from the matrix, not a causal test."}
```

Inferences are generated only for conflicts and comparable groups, and their
`based_on` points to the actual documents. No inference is labeled as a finding.

### 6. Coverage and selection limits

`coverage` reports documents supplied/parsed/full-text, fields, reported cells,
cell coverage, comparable/total pairs, selection limit, and the no-pooling
statement. The selection limit is explicit: the review covers only supplied
documents and is not a systematic search.

## Status rules

| Condition | Status |
|---|---|
| no documents | `empty` |
| one document | `partial`; summary says a single-paper summary is not a multi-document comparison |
| >= 2 docs, core fields mostly unreported | `partial` |
| >= 2 docs, matrix built | `ok` (conflicts are allowed; they are findings) |
| unreadable document | document skipped + uncertainty; `partial` if all fail |

`ok` does not mean the papers agree; it means the comparison was executed with
locators and explicit limits.

## Contract handling

`output_contract` is preserved verbatim. Aliases: `matrix`/`comparison_matrix`
-> `matrix`; `comparability`; `agreements`; `conflicts`; `coverage`;
`synthesis`/`inferences` -> `synthesis_inferences`; `documents`; `fields`;
`source_findings`. Unknown keys become `null` and are listed in
`contract_compliance.unmapped`.

## Failure handling

| Situation | Action |
|---|---|
| No documents | `empty`; no fabricated matrix |
| One document | `partial`; single-paper limitation in summary |
| Missing workorder fields | defaults used; extra fields appended |
| Unreported cell | `null` + `unreported`; counted as missing, never zero |
| Override quote not found | rejected; listed; original cell retained |
| Duplicate source_document_id | second path skipped; uncertainty |
| PDF has no text layer | no OCR; document skipped/partial |
| Documents use different metrics/units | pair not comparable; no conversion/pooling |
| Conflict with no reported conditions | inference says "unreported differences", confidence low |
| Contract expects a pooled effect | not produced; `pooling: not_attempted` and reason |

## Limits

- Keyword extraction can miss a field phrased unusually or pick a nearby
  sentence; the quote makes this visible, but it is not a semantic parser.
- `value` for outcomes may be a whole sentence; quantitative effect harmonization
  is not implemented.
- Comparability is string-based, not ontology-based; synonyms can be marked
  different unless an override normalizes them.
- Agreement direction is lexicon-based; a paper that reports both increase and
  decrease in one sentence becomes `mixed`.
- No risk-of-bias, quality, or GRADE appraisal.
- No meta-analysis, no pooled confidence interval, no causal attribution.
- Only supplied documents are covered; absence of a paper is not evidence.

## Minimal example

`examples/mini_workorder.json` is labelled **SYNTHETIC EXAMPLE — NOT A FORMAL
CASE ANSWER**. It contains two comparable adsorption papers with opposite
directions (methylene blue on activated carbon) and agent overrides for the core
cells. Expected: 2 documents, 1 comparable pair, 1 conflict, `pooling:
not_attempted`, `status: ok`. See `examples/expected.md`.

```bash
python "$SKILL_DIR/scripts/run.py" --input "$SKILL_DIR/examples/mini_workorder.json" \
  --out /tmp/mini_syn --work /tmp/mini_syn_work
python "$SKILL_DIR/scripts/validate.py" --input "$SKILL_DIR/examples/mini_workorder.json" \
  --result /tmp/mini_syn/result.json
```

## Files

```
SKILL.md
scripts/run.py                 matrix, comparability, agreements, inference, artifacts
scripts/validate.py            coverage/locators/comparability/inference checks
scripts/selftest.py            synthetic 3-doc + single + empty test
scripts/reading_common.py      shared IO/PDF/validation helpers
references/method.md           extraction, comparability and synthesis rules
references/output-contract.md  field-by-field schema
references/failure-modes.md    missing cells, unlike datasets, single paper
examples/mini_workorder.json   synthetic 2-doc workorder
examples/expected.md           expected synthetic output
```

Version 1.0.0. Python 3.10+. Optional PyMuPDF/pypdf/poppler for PDFs.
