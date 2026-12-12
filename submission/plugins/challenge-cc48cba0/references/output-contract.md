# Bib Hygiene — output contract

`/app/output/result.json` is the machine-readable contract result. This document
lists every field, its type and its invariants. `plugin_report.json`,
`artifacts/library.clean.bib`, `artifacts/manuscript.patched.tex`,
`artifacts/key_map.json`, `artifacts/hygiene_report.md` and
`artifacts/hygiene_report.json` are companion outputs.

## Top level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | copied from `case.json` (`case_id`/`id`/`caseId`/metadata); `"unknown"` only when the input has no id |
| `challenge_id` | string | exactly `challenge-cc48cba0` |
| `status` | enum | `ok`, `partial`, `empty`, `error` |
| `output_contract` | object/null | verbatim copy of `case.json.output_contract`, or `null` |
| `summary` | string | non-empty; says what was produced and what remains |
| `plugin` | object | `{id, version, protocol, dry_run}`; id/version match `plugin/manifest.json` |
| `permissions` | object | declared/used/denied, network flag, scope, host_used |
| `actions` | array | ordered actions with `seq`, `action`, `target`, `permission`, `dry_run`, `result`, `detail` |
| `artifacts` | array | written files with `path`, `kind`, `sha256`, `bytes`, `plugin_path`, `written` |
| `evidence` | array | claim/source/locator/quote for critical/high/medium issues |
| `uncertainty` | array | strings; never empty-handed when something is unknown |
| `missing` | array | missing files and fields, with reasons |
| `sources` | array | `{path, role, sha256, status}` for case/task/bib/tex |
| `change_records` | array | plugin and host changes with version |
| `validation` | object | `{ok, errors, warnings, checks}` |

## Task-specific fields

### `metrics`

| Field | Type | Meaning |
|---|---|---|
| `entries_in` | int | parsed entries before dedup |
| `entries_out` | int | entries in `library.clean.bib` |
| `duplicate_groups` | int | groups with at least two members |
| `entries_merged` | int | members removed by merge |
| `probable_duplicate_pairs` | int | similarity >= 0.92 pairs, not merged |
| `keys_changed` | int | `len(key_map)` |
| `pruned_entries` | int | entries removed by `prune_uncited` |
| `citations` | int | citation occurrences in the manuscript |
| `unresolved_citations` | int | keys in the patched manuscript without a clean entry |
| `uncited_entries` | int | clean entries never cited (0 if `\nocite{*}`) |
| `missing_required_fields` | int | count of missing required-field findings |
| `issues_by_severity` | object | counts for critical/high/medium/low/info |

Invariant: `entries_out + entries_merged + pruned_entries == entries_in` unless the
input contains entries that could not be parsed; parse failures are `error`/`empty`
and are stated separately.

### `duplicates`

Array of groups:

```json
{
  "group_id": "G001",
  "canonical_key": "smith2021green",
  "member_keys": ["smith2021green", "Smith2021"],
  "merged_from": ["Smith2021"],
  "basis": "doi | title_author_year | probable_duplicate | single",
  "confidence": 0.95,
  "auto_merged": true,
  "field_conflicts": [
    {"field": "journal", "kept": "...", "discarded": "...", "kept_from": "...", "discarded_from": "..."}
  ]
}
```

`merged_from` must be a subset of `member_keys` and must not contain
`canonical_key`. Every removed input key appears exactly once across all groups.

### `key_map`

Object mapping every old key whose spelling changed to its new key. A key that
was merely merged into an identical canonical key is not in `key_map`; it is in
`duplicates`. The map may contain multiple old keys pointing to the same new key.

### `citations`

| Field | Type | Meaning |
|---|---|---|
| `occurrences` | int | all citation occurrences, including repeated keys |
| `unique_keys` | int | distinct cited keys, excluding `*` |
| `resolved_by_key_map` | int | occurrences whose key was renamed |
| `unresolved` | array | sorted keys with no clean entry |
| `unresolved_count` | int | `len(unresolved)` |
| `uncited` | array | clean keys not cited (capped at 200) |
| `uncited_count` | int | full count |
| `wildcard_nocite` | bool | `\nocite{*}` present |
| `pruned_keys` | array | keys removed by `prune_uncited` (only when pruning) |
| `note` | string | present when no manuscript was supplied |

Invariant: every key in `unresolved` appears in the patched manuscript and not in
`library.clean.bib`. Every other cited key resolves.

### `issues`

```json
{
  "id": "I0001",
  "code": "invalid_doi",
  "severity": "high",
  "message": "DOI field does not contain a recognisable DOI",
  "source": "library.bib",
  "locator": "@lee2019cohort (line 46) / doi",
  "entry_keys": ["lee2019cohort"],
  "auto_fixed": false,
  "evidence": "10.abc/xyz"
}
```

- `severity` is one of `critical`, `high`, `medium`, `low`, `info`.
- `locator` must let a human find the entry/field or the manuscript line.
- `evidence` is truncated to 160 characters and redacted.
- `auto_fixed: true` means the clean artifact already reflects the change; the
  issue remains visible for audit.
- Issues are sorted by `(severity rank, code, locator)`; at most 2,000 are kept
  and `issues_truncated` is set if more existed.

### `privacy`

| Field | Type | Meaning |
|---|---|---|
| `workspace_confined` | bool | all reads stayed under the workspace |
| `network_used` | bool | always `false` |
| `private_fields_stripped` | int | count of stripped `file`/`annote`/... fields |
| `secrets_redacted` | int | count of credential-pattern hits |
| `absolute_paths_in_output` | int | workspace paths replaced by `${WORKSPACE}` |
| `sensitive_files_denied` | array | denied credential-like file requests |

Invariant: the strings `PRIVATE_NOTE_CANARY_7f3a` and the synthetic `sk-...`
value never appear in any artifact or in `result.json`.

### `input_integrity`

| Field | Type | Meaning |
|---|---|---|
| `unchanged` | bool | all input hashes match before/after |
| `plugin_reported_unchanged` | bool | the plugin's own check |
| `dry_run` | bool | request mode |
| `workspace_writes` | int | plugin writes to workspace (0 in dry-run) |
| `files` | array | path, sha256_before, sha256_after, unchanged |

### `contract_compliance`

| Field | Type | Meaning |
|---|---|---|
| `present` | bool | contract existed |
| `preserved` | bool | contract echoed verbatim |
| `mapped` | array | keys resolved to result fields |
| `unmapped` | array | keys with no known result field |
| `values` | object | value per contract key; unknown keys are `null` |

Recognised aliases: `entries_out`, `entries_in`, `duplicates`,
`unresolved_citations`, `citations`, `key_map`, `issues`, `hygiene_report`,
`status`, `summary`. Unknown keys are not dropped: they are null and listed.

## `validation`

```json
{
  "ok": true,
  "errors": [],
  "warnings": [],
  "checks": [{"name": "output_keys_unique", "ok": true, "detail": "6 keys"}]
}
```

`ok` is false when any structural check fails. `status: partial` with
`validation.ok: true` is normal: the library is structurally coherent but has
review items. `status: error` normally has `validation.ok: false`.

## Artifact invariants

- Every artifact in `result.json` exists under `/app/output/artifacts/` when
  `written: true`, and its SHA-256 matches the file.
- `library.clean.bib` keys are unique and portable.
- `manuscript.patched.tex` is a copy; the input `.tex` is unchanged.
- `key_map.json` equals `result.key_map`.
- `hygiene_report.md` and `hygiene_report.json` are generated from the same run
  and state the dry-run flag and status.
- No artifact contains a credential, private canary or absolute workspace path.

## Explicit non-claims

- No official score, benchmark comparison or human review is represented.
- No DOI, year, author, venue or citation is invented. Missing values stay
  missing and are listed.
- `status: ok` does not mean the bibliography is publication-ready; it means no
  critical/high issue was detected by these rules.
