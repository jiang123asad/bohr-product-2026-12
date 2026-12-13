# Output contract

challenge-44dab433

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
| `uncertainty` / `uncertainties` | array | identical public views of known limits and unresolved questions |
| `missing` | array | input fields, citations or sections the author must supply |
| `sources` | array | input path, hash and `ok`/`missing`/`unreadable` |
| `change_records` | array | action, version and deterministic timestamp |
| `validation` | object | `ok`, `errors`, `warnings` |


## Task-specific fields

- `text` is always the complete revised manuscript string; `manuscript`,
  `revised_manuscript` and `main_result` expose the same full text for contract
  compatibility. The validator rejects any truncated or stale alias.
- `original_manuscript` is the untouched input and is independently re-read from
  the case by `validate.py`.
- `rationale` is the per-span decision list; CSV and JSON are equivalent. Each
  row carries `sentence_text`, absolute source span/sentence offsets,
  `proposed_action` and final `action`. For an accepted alternative agent
  rewrite, `replacement_scope: sentence` identifies the complete final sentence.
- `fidelity` reports number, citation and necessary-limitation checks plus
  `defensive_targets` and `decision_coverage` final-response audits.
- `diff_text` is the unified diff; `diff.patch` is the file.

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
7. `validate.py` re-reads the input; it does not trust `result.json` alone and
   never treats classification against an empty evidence string as validation.
8. Number and citation fidelity uses occurrence multisets, so deleting one of
   two identical values is still detected as a loss.
9. No-edit input and all bytes outside the authorized edit range are preserved;
   locked text is never patched. Unresolved constraints produce `partial`.
10. A final `remove`/`rewrite` row is valid only when its recorded source target
    actually changed. All other changed bytes must remain inside actionable
    defensive sentences; retained/flagged spans and necessary limitations are
    not silently rewritten by `--edits`.
11. A rejected `--edits` candidate leaves the complete deterministic revision in
    every public response view and records `edits_rejected`; baseline decisions
    are never presented as edits applied by an unchanged candidate.

## Contract aliases

Recognized aliases are filled only when the target key is absent. Unknown keys
become `null` and appear in `contract_compliance.unmapped`. The original
contract is never mutated.
