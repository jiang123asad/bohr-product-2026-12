# Output contract — classification, naming, dedup

`/app/output/result.json` is UTF-8 JSON with the standard fields plus:

| Field | Type | Meaning |
|---|---|---|
| `taxonomy` | object | effective dimensions, topic definitions, synonyms and naming config |
| `records` | array | one row per input record |
| `renames` | array | complete rename map |
| `duplicate_groups` | array | one object per group of >= 2 records |
| `unresolved_items` | array | records needing human review, with reason |
| `counts` | object | records, by_type, by_status, by_topic, duplicate_groups, duplicate_records, renamed, collisions, unclassified, missing_title, missing_year |
| `missing` | array | `title:<id>` / `year:<id>` entries |
| `outputs` | object | CSV/JSON artifact names |

## `records[]`

```json
{
  "record_id": "R001",
  "source_path": "files/paper.pdf",
  "title": "...",
  "authors": "Chen, L.; Ortiz, M.",
  "year": 2023,
  "doi": "10.5555/synth.2023.101",
  "type": "article",
  "status": "published",
  "topics": ["machine-learning", "soil-carbon"],
  "topic_primary": "machine-learning",
  "confidence": 0.85,
  "proposed_name": "2023_chen_deep-learning-soil-carbon-prediction.pdf",
  "duplicate_group": "DG001",
  "duplicate_of": null,
  "version_role": "canonical",
  "rename_action": "keep_primary"
}
```

`confidence` is the topic confidence. Classification evidence is stored in
`result.json.records[].classification.evidence` in the working object; the CSV
keeps the decision columns.

## `renames[]`

```json
{
  "record_id": "R001",
  "old_path": "files/paper.pdf",
  "new_name": "2023_chen_deep-learning-soil-carbon-prediction.pdf",
  "action": "keep | keep_primary | archive_duplicate",
  "collision": "",
  "reason": "template=...; type=article; topic=machine-learning",
  "duplicate_of": ""
}
```

Invariants:

1. Exactly one rename row per record.
2. `new_name` equals the record's `proposed_name`.
3. Names are unique case-insensitively.
4. A non-canonical duplicate has `action: archive_duplicate` and a
   `duplicate_of`; the canonical has `keep_primary`.
5. `old_path` may be empty for a metadata-only record; it is never invented.

## `duplicate_groups[]`

```json
{
  "duplicate_group": "DG001",
  "canonical_id": "R001",
  "member_ids": ["R001", "R002", "R003", "R010"],
  "basis": ["doi", "sha256", "title_author_year"],
  "confidence": 0.99,
  "members": [
    {"record_id": "R002", "version_role": "preprint_version",
     "basis": ["title_author_year:1.000"]}
  ]
}
```

Invariants:

- `canonical_id ∈ member_ids`.
- `len(member_ids) >= 2`.
- A member appears in at most one group.
- For each non-canonical member, `records[].duplicate_of == canonical_id`.
- `basis` is a list of rule families, not free text.

## Contract echo

`output_contract` is a verbatim copy. Known aliases:

| Contract key | Result key |
|---|---|
| `classification` | `records` |
| `rename_map` | `renames` |
| `duplicate_groups` / `dedup` / `duplicates` | `duplicate_groups` |
| `taxonomy` | `taxonomy` |
| `unresolved_items` | `unresolved_items` |

Any other key gets a `null` placeholder and an entry in
`contract_compliance.unmapped`; the original object is never edited.

## Artifacts

| File | Kind | Rows / content |
|---|---|---|
| `classification.csv` | table | one row per record |
| `rename_map.csv` | rename-map | one row per record |
| `duplicates.csv` | table | one row per duplicate group |
| `taxonomy.json` | taxonomy | effective vocabulary |
| `review.md` | report | taxonomy, classification, groups, rename map, limits |

`result.json.artifacts[]` lists each artifact with a SHA-256, and `sources[]`
lists every input file with a SHA-256. Empty input produces empty arrays and
`status: empty`, not a fabricated example.
