# Output contract

challenge-4ca18f1d

## Common fields

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | copied from input, or case directory name if absent |
| `challenge_id` | string | `challenge-4ca18f1d` |
| `status` | `ok` / `partial` / `empty` / `error` | honest completion state |
| `output_contract` | object or null | verbatim copy of the input contract |
| `summary` | string | what was produced, in one or two sentences |
| `artifacts` | array | path, kind, note, bytes and SHA-256 for every output file |
| `evidence` | array | term-linked evidence rows; same rows as `evidence.json` |
| `uncertainty` | array | known limits and unresolved questions |
| `missing` | array | missing targets, definitions, boundaries or evidence |
| `sources` | array | input-file hash manifest |
| `change_records` | array | action, version and deterministic execution note |
| `validation` | object | `ok`, `errors`, `warnings` |
| `contract_compliance` | object | preserved, filled, unmapped, null keys |

Task fields: `terms`, `pending`, `conflicts`, `changes`, `stats`, `coverage`,
`literature_sources`, `source_summary`, `change_requests`,
`maintenance_requests`, `extraction_notes`, `language`, `domain`.

## Term fields

| Field | Meaning |
|---|---|
| `term_id` | stable `T0001` id from sorted normalized keys |
| `source_term` / `target_term` | attested English / Chinese expressions; target may be empty only for pending |
| `source_lang` / `target_lang` | script detection |
| `domain` | domain or sub-direction; defaults to input domain |
| `definition` / `definition_status` | brief meaning; `present` or `missing` |
| `usage_boundary` / `boundary_status` | explicit scope, caveat or register; `present` or `missing` |
| `example` | usage example supplied by input or found in a content file |
| `aliases` | semicolon-separated synonyms and attested abbreviation/full form |
| `abbreviation` / `full_form` | paired only when both forms co-occur in a source |
| `forbidden_variants` | expressions to avoid, kept separate from aliases |
| `confidence` | supplied high/medium/low, or default; never a substitute for `evidence_level` |
| `evidence_level` | A/B/C/D as defined in `method.md` |
| `confidence_basis` | why the level was assigned |
| `quote` / `quote_status` | primary quote and `verified_source`, `explicit_record_unverified`, `missing` |
| `source_locator` | most specific verified locator, else supplied locator |
| `source_id` | structured literature source id if supplied |
| `evidence_ids` | semicolon-separated ids resolving in `evidence.json` |
| `evidence_count` | number of linked evidence rows |
| `collection_status` | `collected`; kept separate from `status` |
| `review_status` | `ready`, `needs_evidence`, `needs_boundary_or_definition`, `conflict`, `pending` |
| `status` | workflow state `ok`, `conflict`, `pending`, `incomplete_variant` |
| `conflict_group` / `conflict_targets` | conflict group and candidate targets |
| `notes` | recorded reason or empty |

## Evidence fields

`evidence.json` has `{"schema": "bilingual-terms-evidence/v2", "evidence": [...]}`.
Each row carries `evidence_id`, `term_id`, `term_ids`, `source_term`,
`target_term`, `source_id`, `title`, `locator`, `quote`, `quote_verified`,
`verification`, `read_scope`, `match`, `status` and `notes`. `match` is one of
`source_and_target`, `source_only`, `explicit_evidence_record`,
`input_record_only` or `input_reference_only`. A missing quote stays empty; it
is never replaced by the term string.

## Sources fields

`sources.json` has `sources` (literature metadata: `source_id`, `title`,
`authors`, `year`, `venue`, `doi`, `url`, `kind`, `access`, `status`,
`read_scope`, `card_ref`, `card_file`, `local_file`, `sha256`, `chars`,
`same_paper_as`), `input_files` (all input files with hashes, roles, chars and
read scope) and `summary`. A source card and its `sources.json` record are one
source and are not double counted.

## Changes fields

`changes.json` contains `merge_duplicate`, `flag_conflict`, `link_abbreviation`,
`attach_evidence`, `mark_evidence_gap`, `record_evidence_gap_pending` and
`record_change_request`. Merge rows
carry `rows_merged`, kept locator and merged locators. Conflict rows carry
candidate targets and locators. Abbreviation rows carry abbreviation, full form,
source id, locator and quote.

## Status semantics

- `ok`: the requested artifact is complete under the available tools; no known
  structural error and no unresolved flag.
- `partial`: a real artifact exists, but a section, target, boundary, citation
  or evidence is missing or flagged; `uncertainty`, `missing` and `pending.json`
  explain why.
- `empty`: no usable input; no content is fabricated; empty artifacts are still
  written so the contract has all files.
- `error`: the input could not be read or the run could not start; no partial
  artifact is claimed.

## Invariants

1. `output_contract` is copied verbatim, never normalized.
2. Every artifact path in `artifacts` exists and its SHA-256 matches the file.
3. Every factual output sentence has an input locator or is marked as a
   placeholder/gap.
4. No number, citation, DOI, author, result or translation is invented.
5. The same input produces the same ordered ids and the same bytes.
6. A missing optional field is `null` or absent, never a guessed value.
7. `validate.py` re-reads the input and companions; it does not trust
   `result.json` alone.
8. Every term has at least one evidence id resolving in `evidence.json`; every
   `quote_verified=true` quote is re-found in a supplied input file.
9. Every abbreviation is attested in the input and has a `link_abbreviation`
   change with a locator.
10. `stats`, `coverage`, CSV and JSON mirrors agree on row counts.

## Contract aliases

Recognized aliases are filled only when the target key is absent. Unknown keys
become `null` and appear in `contract_compliance.unmapped`. Required contract
fields that are missing or null are validation errors; optional/null contract
fields are warnings. The original contract is never mutated.
