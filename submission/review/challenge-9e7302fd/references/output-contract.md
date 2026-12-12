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
| `stats_inventory` | array | statistical sentences |
| `severity_counts` | object | high/medium/low/info |
| `overall` | enum | high/medium/low/not_assessable |
| `counts` | object | issues, severities, domains_with_concerns, stats_rows |
| `evidence` | array | `{claim, source, locator}` |
| `uncertainty` | array | clean-review caveat, unknown design, scope |
| `missing` | array | absent fields |
| `sources` | array | input hashes |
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
  "assumption_checked": false
}
```

`p_values` and `tests` must be present in the row's quote; every reported p-value
must appear in the manuscript.

## Severity

`high` if any high; `medium` if any medium; `low` if any low; `not_assessable` if
no text. `status` is `partial` when any issue exists, otherwise `ok`.

## Artifacts

`methods_report.md`, `issues.csv`, `checklist.csv`, `stats_inventory.csv`.

## Contract aliases

`report → issues`, `issues → issues`, `checklist → checklist`,
`statistics → stats_inventory`. Unknown keys get `null` + `unmapped`.
