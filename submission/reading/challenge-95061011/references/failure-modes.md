# Failure modes

## No corpus

| Situation | Action |
|---|---|
| No workorder documents and no PDFs/text | `empty`; summary says no comparison attempted |
| Workorder paths all missing | basename search; if still missing, `empty` + uncertainty |
| Only `task.md`/README under `/input` | excluded from corpus; `empty` |

## Single paper

A one-column matrix is produced, but:

- `status: partial`;
- summary: "Single-paper summary does not satisfy multi-document comparison";
- `missing` names "at least two corpus documents";
- comparability pairs = 0; no agreements/conflicts;
- no synthesis inference about cross-paper agreement.

This prevents a paper summary from being presented as a review.

## Missing cells

| Problem | Action |
|---|---|
| Field not mentioned | `value: null`, `status: unreported`, `quote: null` |
| Only a figure reports the effect | unreported; no pixel extraction |
| Field sentence ambiguous | keyword score tie -> earlier sentence; quote exposes it |
| Metric name differs (`removal` vs `degradation`) | comparability `different`; no pooling |
| Units differ (`%` vs `mg/g`) | comparability `different`; no conversion |
| Pollutant differs (MB vs RhB) | not comparable; conflict retained |
| Budget unknown | `unknown`; does not by itself block comparability |

An unreported cell is never filled with 0, "N/A", or an inferred value.

## Overrides

| Problem | Action |
|---|---|
| No quote | rejected |
| Quote not verbatim in the declared paragraph | rejected |
| Unknown document id | rejected |
| Unknown field | rejected |
| Paragraph id missing | rejected |
| Value without quote | rejected |
| Valid override | replaces the cell; accepted list records doc/field/paragraph |

Rejections are in `overrides_rejected` and `uncertainty`. The original cell is
retained.

## Unlike datasets / dyes

The Skill never pools them. Specific behavior:

- comparability pair is `not_comparable` and lists the differing dimensions;
- `pooling: not_attempted` with a reason;
- a conflict may still be reported as a conflict, with an inference explicitly
  saying that the difference may be associated with material/pollutant/task,
  confidence 0.45, and a causal caveat;
- no numeric average, no pooled effect size, no "overall performance" number.

## Conflicting papers

A conflict is a valid finding:

- `agreements[i].state = conflict`;
- both directions and quotes are retained;
- `conflicts` includes the object;
- an inference is emitted, tagged `inference: true`, with both documents as
  premises;
- the summary says how many conflicts remain.

The Skill does not decide which paper is right and does not average the effects.

## Duplicate documents

| Situation | Action |
|---|---|
| Same path declared twice | second skipped; no duplicate column |
| Same paper under preprint + published paths | both kept; reviewer must resolve |
| Same DOI under different ids | not automatically merged; duplicate ids are an error only if identical |
| Same source_document_id twice | second path skipped; uncertainty |

## Unreadable documents

| Situation | Action |
|---|---|
| Encrypted PDF | document skipped/partial; no OCR or invented text |
| Scanned PDF | no text layer -> empty paragraphs -> uncertainty; not silently treated as unreported evidence |
| Corrupt JSON | load error recorded; document skipped |
| Non-UTF-8 text | decode errors replaced; uncertainty notes source quality |

## Contract and validation

| Situation | Action |
|---|---|
| Contract asks for pooled effect | not produced; `pooling: not_attempted` and reason; unknown key `null` |
| Contract expects a flat table | `matrix` object + CSV artifact; contract key mapped where recognized |
| Validator finds quote mismatch | fix the override or the extraction; do not edit the quote to fit the value |
| Validator finds pair count mismatch | regenerate; never hand-edit `result.json` |
| Single doc status ok | invalid; status must be `partial` |

## Status matrix

| Documents | Core fields | Status |
|---|---|---|
| 0 | — | `empty` |
| 1 | any | `partial` |
| >= 2 | mostly missing | `partial` |
| >= 2 | matrix built | `ok` (conflicts allowed) |
| any | unreadable all | `partial`/`error` |
