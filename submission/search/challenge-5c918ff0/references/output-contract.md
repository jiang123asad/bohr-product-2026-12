# Output contract: federated search merge

`/app/output/result.json` is the single machine-readable deliverable. Extra
fields are allowed; required fields are never omitted.

## Top level

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | From `case_id`/`caseId`/`id`/`name`; `unknown-case` if absent |
| `challenge_id` | string | `challenge-5c918ff0` |
| `skill_version` | string | `1.0.0` |
| `status` | `ok`/`partial`/`empty`/`error` | See status rules |
| `output_contract` | any | Verbatim copy of `case.json.output_contract`; `null` if absent |
| `research_question` | string | Copied or empty |
| `summary` | string | One-paragraph account of what was merged and what failed |
| `counts` | object | `input_records`, `unique_works`, `duplicate_records_merged`, `duplicate_groups`, `sources_total`, `sources_ok`, `sources_partial`, `sources_failed`, `works_with_conflicts`, `single_source_works` |
| `source_status` | array | One row per supplied source, including failures |
| `merged_records` | array | One entry per unique work, in deterministic order |
| `records` | array | Alias of `merged_records` |
| `dedup_groups` | array | Every group, including singletons, with pair decisions |
| `duplicates` | array | Groups with two or more members |
| `dedup_decisions` | array | Pair-level merge decisions |
| `near_miss_pairs` | array | High-similarity pairs that were not merged, with reasons |
| `field_provenance` | object | `work_id -> field -> [entries]` |
| `coverage_matrix` | object | Per-source and per-field coverage |
| `conflicts` | array | Field-level conflicts |
| `missing` | array of strings | Missing fields and failed sources |
| `evidence` | array | Claim / source / locator triples |
| `uncertainty` | array of strings | Honest limits |
| `sources` | array | Input path, sha256, bytes, status |
| `artifacts` | array | Output path, kind, sha256 |
| `queries` | array | Query log found in the case |
| `parameters` | object | Effective priority, thresholds |
| `task_brief` | string | First 800 chars of `/input/task.md` |
| `task_sha256` | string | SHA-256 of `task.md`, `""` if absent |
| `notes` | string | Contract alias for `summary` when requested |
| `change_records` | array | Run timestamp, action, version, detail |
| `contract_compliance` | object | `present`, `filled`, `unmapped` |
| `validation` | object | Internal self-check (the independent `validation.json` is stronger) |

## `source_status[*]`

| Field | Meaning |
|---|---|
| `source_db` | Display name exactly as supplied |
| `status` | Normalised status |
| `status_raw` | Original status string |
| `error` | Error message, or `""` |
| `query`, `query_id` | Block-level query provenance |
| `records_returned` | Number of records parsed from this block |
| `fields_present` | `{field: count}` over this source's records |
| `fields_missing` | `{field: count}` = returned − present |
| `unique_works_only_here` | Work ids found only in this source |
| `unique_work_count` | Length of that list |

## `merged_records[*]`

| Field | Meaning |
|---|---|
| `work_id` | `W0001`… in first-input order |
| `record_ids` | Every input record merged into this work |
| `title`, `abstract`, `year`, `doi`, `pmid`, `arxiv_id`, `venue`, `publication_type`, `url`, `authors` | Selected values; missing values are `null`/`""`/`[]` |
| `source_dbs` | Sources that contributed at least one member |
| `field_provenance` | `{field: [entry]}` |
| `field_status` | `{field: present|missing|conflict}` |
| `conflicts` | Conflict objects for this work |
| `completeness` | Fraction of the 10 canonical fields present |
| `preprint_and_published` | True when both roles are in the group |
| `needs_review` | True when a high-severity conflict remains |

## `field_provenance` entry

| Field | Meaning |
|---|---|
| `field` | Canonical field name |
| `source_db` | Database that supplied the value |
| `source_field` | Actual raw key, e.g. `article_title`, `ids.doi` |
| `raw_value` | Original value, truncated at 600 chars for storage |
| `normalized_value` | Value after the documented normalisation |
| `request` | Request/query id at record or block level |
| `query` | Query text |
| `record_id` | Member record that supplied the value |
| `selected` | True for the value written to the merged field |

## `coverage_matrix`

```
{
  "sources": [source_status rows with fields_present/missing],
  "by_field": {
    "title": {
      "sources_with_field": [...],
      "sources_without_field": [...],
      "coverage_ratio_all_sources": 0.6,
      "coverage_ratio_active_sources": 1.0
    }
  },
  "active_sources": [...],
  "failed_sources": [{"source_db": ..., "status": ..., "error": ...}],
  "single_source_works": ["W0002", ...]
}
```

`coverage_ratio_all_sources` includes failed sources in the denominator; this is
the honest ratio when a database was unavailable. The active ratio is shown
next to it, never instead of it.

## Status rules

| Status | Condition |
|---|---|
| `ok` | ≥1 record, all sources `ok`/`empty`, no high-severity conflict |
| `partial` | ≥1 record, but a source failed/partial or a high-severity conflict remains |
| `empty` | 0 records, no source failure |
| `error` | input missing/unparseable or all present sources failed |

## Invariants checked by `validate.py`

1. `case_id` matches the input.
2. Every input record id appears exactly once across merged works.
3. No unknown record id appears in the output.
4. Every input source has a `source_status` row.
5. A failed source is not reported as `ok`.
6. Overall status is not `ok` when any source failed.
7. `counts.input_records` and `counts.unique_works` match the data.
8. Every selected DOI exists in some provenance entry.
9. Every provenance `source_field` exists on its member record.
10. Coverage counts do not exceed records returned.
11. `output_contract` is preserved verbatim.
12. `sources` and `artifacts` hashes match the files on disk.

## Contract adapter

If `case.json.output_contract` exists:

1. it is copied verbatim to `result.output_contract`;
2. recognised keys are also written at top level (`merged_records`,
   `duplicates`, `source_status`, `coverage_matrix`, `notes`, etc.);
3. nested `required_fields`/`fields`/`properties`/`required` are expanded;
4. unknown keys get `null` and are listed in `contract_compliance.unmapped`;
5. no value is invented to satisfy a key.
