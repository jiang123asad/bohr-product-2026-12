# Output contract

challenge-4ca18f1d

## Common fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | copied from `case.json` |
| `challenge_id` | string | the fixed challenge id |
| `status` | `ok` / `partial` / `empty` / `error` | honest completion state |
| `output_contract` | object or null | verbatim copy of the input contract |
| `summary` | string | what was produced, in one or two sentences |
| `artifacts` | array | path, kind, note and SHA-256 for every output file |
| `evidence` | array | claim, source, locator and quote where available |
| `uncertainty` | array | known limits and unresolved questions |
| `missing` | array | input fields, citations or sections the author must supply |
| `sources` | array | input path, hash and `ok`/`missing`/`unreadable` |
| `change_records` | array | action, version and deterministic timestamp |
| `validation` | object | `ok`, `errors`, `warnings` |


## Task-specific fields

- `terms` is the list of term rows; CSV and JSON carry the same rows.
- `pending` lists missing targets and conflicts; it is not a second term table.
- `sources` records input hashes; `evidence` maps each term to a locator and quote.
- `changes` records dedup merges and conflict flags.
- `stats` is the count summary; it must match the tables.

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
3. Every factual output sentence has an input locator or is marked as a
   placeholder.
4. No number, citation, DOI, author, result or translation is invented.
5. The same input produces the same ordered ids and the same bytes.
6. A missing optional field is `null` or absent, never a guessed value.
7. `validate.py` re-reads the input; it does not trust `result.json` alone.

## Contract aliases

Recognized aliases are filled only when the target key is absent. Unknown keys
become `null` and appear in `contract_compliance.unmapped`. The original
contract is never mutated.
