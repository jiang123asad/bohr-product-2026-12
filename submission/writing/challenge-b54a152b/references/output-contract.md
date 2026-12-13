# Output contract

challenge-b54a152b

## Common fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | copied from `case.json` |
| `challenge_id` | string | the fixed challenge id |
| `status` | `ok` / `partial` / `empty` / `error` | honest completion state |
| `output_contract` | object or null | verbatim copy of the input contract |
| `summary` | string | what was produced, in one or two sentences |
| `artifacts` | array | path, kind, note and SHA-256 for every output file |
| `evidence` | array | one row per claim: claim id, source record, locator, direct quote and match type |
| `uncertainty` | array | known limits and unresolved questions |
| `missing` | array | input fields, citations or sections the author must supply |
| `sources` | array | input path, hash and `ok`/`missing`/`unreadable` |
| `change_records` | array | action, version and deterministic timestamp |
| `validation` | object | `ok`, `errors`, `warnings` |


## Task-specific fields

- `manuscript` / `text` is the clean discussion body.
- `annotated_manuscript` keeps source markers for audit but is not the deliverable body.
- `claim_map` maps each drafted sentence to a record and locator.
- `evidence` / `evidence_log` contain the corresponding direct source quote and a stable claim id; their row count equals `claim_map` for non-empty runs.
- `language` copies an explicit input/output-contract language declaration. `zh` selects Chinese section headings; canonical section ids remain stable.
- `edit_gate` is `null` without `--edits`; otherwise it records `accepted`/`rejected`, sentence counts, candidate path and rejection reasons. Rejection keeps the baseline manuscript and forces `partial`.
- `checklist` is a list of D1-D8 records; `lint_report` is the pre-entry span log, including `blocked_before_entry` for rejected agent prose.

## Status semantics

- `ok`: the requested artifact is complete under the available tools; no known
  structural error and no unresolved flag.
- `partial`: a real artifact exists, but a section, target, citation or tool is
  missing or flagged; `uncertainty` and `missing` explain why.
- `empty`: no usable input; no content is fabricated.
- `error`: the input could not be read or the run could not start; no partial
  artifact is claimed.

## Invariants

1. `output_contract` is copied verbatim, never normalized.
2. Every artifact path in `artifacts` exists and its SHA-256 matches the file.
3. Every factual output sentence has an input locator and a direct `evidence` quote; the validator resolves both to the re-read input units.
4. No number, citation, DOI, author, result or translation is invented or silently deleted by cleanup.
5. The same input produces the same ordered ids and the same bytes.
6. A missing optional field is `null` or absent, never a guessed value.
7. `validate.py` re-reads the input; it does not trust `result.json` alone.
8. `empty` and `error` runs need only the honest result shell; the validator does not demand a nonexistent discussion body for those states.

## Contract aliases

Recognized aliases are filled only when the target key is absent. Unknown keys
become `null` and appear in `contract_compliance.unmapped`. The original
contract is never mutated.
