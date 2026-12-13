# Output contract — methods and statistics review

## Top-level

| Field | Type | Invariant |
|---|---|---|
| `case_id` | string | from input |
| `challenge_id` | string | `challenge-9e7302fd` |
| `status` | enum | ok/partial/empty/error |
| `output_contract` | any | verbatim |
| `manuscript_title` | string | from input |
| `design` | string | detected design or `not_reported` |
| `sample_sizes` | array | all reported sizes, sorted unique |
| `tests` | array | detected test names |
| `issues` | array | located issues |
| `checklist` | array | 9 domains |
| `stats_inventory` | array | statistical sentences with explicit `ci_levels` |
| `reporting_facets` | array | sample-size basis and variable-definition presence/status/locator |
| `severity_counts` | object | high/medium/low/info |
| `overall` | enum | high/medium/low/not_assessable |
| `counts` | object | issues, severities, domains_with_concerns, stats_rows |
| `evidence` | array | `{claim, source, locator}` |
| `uncertainty` | array | clean-review caveat, unknown design, scope |
| `missing` | array | absent fields |
| `sources` | array | input hashes; unavailable declared sources are `not_checked` |
| `scope` | object | built-in review scope plus task path/status/hash/excerpt |
| `manuscript_status` | string | reviewed/empty/not_checked |
| `not_checked` | array | declared source path and reason |
| `change_records` | array | actions |
| `validation` | object | rewritten by validator |
| `contract_compliance` | object | mapped/unmapped |

## Issue

```json
{
  "issue_id": "M001",
  "domain": "sample_size",
  "severity": "high",
  "locator": "manuscript#p1/§Results/¶3/s1",
  "quote": "A second experiment with n = 2 showed p = 0.000.",
  "finding": "A reported sample size is 2, which is too small for the stated test.",
  "recommendation": "Report and justify the sample size; avoid significance testing at n < 3.",
  "confidence": 0.8,
  "confidence_basis": ["explicit manuscript sentence"]
}
```

Invariants:

1. Unique `issue_id`.
2. `domain` in the nine-domain vocabulary.
3. `severity` in high/medium/low/info.
4. `finding` and `recommendation` non-empty.
5. `confidence` in [0,1] with non-empty basis.
6. If `locator` is present, it resolves and `quote` is verbatim at it.
7. A `high` issue must have a locator.
8. A "not reported" issue has no locator and no quote.

## Checklist row

```json
{"domain": "blinding", "status": "not_reported", "evidence": null, "locator": null}
```

Status vocabulary: `pass`, `concern`, `not_reported`, `not_applicable`.
All nine domains appear exactly once. Every `concern` has a corresponding issue in
the same domain.

## Statistics inventory row

```json
{
  "locator": "manuscript#p1/§Results/¶1/s1",
  "quote": "Biochar increased soil organic carbon by 18% (p = 0.03).",
  "tests": "",
  "p_values": "=0.03",
  "effect_size": false,
  "confidence_interval": false,
  "ci_levels": [],
  "assumption_checked": false
}
```

`p_values` (including the exact comparison operator) and `tests` must be present in
the row's quote; every reported p-value must appear in the manuscript. `ci_levels`
is a sorted unique numeric list such as `[90]`, `[95]` or `[99]`; the validator
re-extracts it from the row quote.

## Reporting facet

```json
{"facet": "sample_size_basis", "status": "not_reported", "evidence": null, "locator": null}
```

Facet names are `sample_size_basis` and `variable_definitions`. A `pass` requires
a resolving locator. `not_reported` is a coverage observation, not automatically
an issue, and does not by itself change overall severity or `status`.

## Severity

`not_assessable` if no text; otherwise `high` if any high, `medium` if any medium,
and `low` otherwise (including zero issues). Reviewer and validator share this
function. `status` is `partial` when an issue or unchecked source exists, `ok` for a
clean reviewed manuscript, `empty` for absent text, and `partial` plus
`manuscript_status: not_checked` for a declared source such as `missing.pdf`.

## Artifacts

`methods_report.md`, `issues.csv`, `checklist.csv`, `stats_inventory.csv`.

## Contract aliases

`report → issues`, `issues → issues`, `checklist → checklist`,
`statistics → stats_inventory`. If an alias key is absent, it is written with a deep
copy of the mapped value (for example, `result.report == result.issues` and
`result.statistics == result.stats_inventory`), not merely listed as mapped.
Unknown keys get `null` + `unmapped`.
