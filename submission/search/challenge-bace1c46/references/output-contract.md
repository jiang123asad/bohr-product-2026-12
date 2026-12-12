# Output contract

`scripts/run.py` writes UTF-8 JSON to `/app/output/result.json` and exits 0 even
when the case is empty or missing; `status` and `missing` carry the failure.
`scripts/validate.py` exits 1 on structural errors.

## Top-level object

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string | From `case_id`/`caseId`/`id`/`name`, else `unknown-case` |
| `challenge_id` | string | `challenge-bace1c46` |
| `skill_version` | string | `1.0.0` |
| `status` | `ok`/`partial`/`empty`/`error` | See status rules |
| `output_contract` | object/null | The input contract, echoed verbatim |
| `summary` | string | One-line counts and limits |
| `research_question` | string | From the case, else empty |
| `pico` | object | Normalised `{population, intervention, comparator, outcome, setting}` |
| `counts` | object | Study, design, domain, risk and review counts |
| `studies` | array | One appraisal object per input study |
| `domain_summary` | object | Counts for each of the five judgments |
| `reporting_summary` | object | Mean completeness and union of not-reported items |
| `directness_summary` | object | Counts by direct/partial/indirect/unknown |
| `precision_summary` | object | Counts by adequate/limited/very_limited/not_reported |
| `applicability_summary` | object | Counts by high/moderate/low/unknown |
| `confidence_summary` | object | Counts by high/moderate/low/very_low |
| `not_reported` | array | Union of unassessed domain/reporting items |
| `high_risk` | array | Union of domains with explicit negative evidence |
| `scoring` | object | `numeric_quality_score: null`, `impact_factor: null`, reason |
| `rubric` | object | Version, judgment scale, domains per design, definitions |
| `evidence` | array | Claim / source / locator / quote |
| `uncertainty` | array | Explicit limits and rejected overrides |
| `missing` | array | Missing inputs, text, design, sample sizes, PICO |
| `sources` | array | Path, SHA-256, status, bytes |
| `task_brief` | string | First 800 characters of `task.md` |
| `task_sha256` | string | SHA-256 of `task.md`, empty if absent |
| `parameters` | object | Judgment scale, evidence rules, score policy |
| `notes` | string | Human summary |
| `change_records` | array | At least one run record |
| `artifacts` | array | Path, MIME kind, SHA-256 |
| `contract_compliance` | object | `present`, `filled`, `unmapped` |
| `validation` | object | Self-check: `ok`, `errors`, `warnings`, `checked_at` |

### Status rules

| Condition | Status |
|---|---|
| `case.json` missing or unparseable | `error` |
| No studies supplied | `empty` |
| Any study abstract-only/unreadable, design unknown, or no PICO | `partial` |
| All studies full text, designs known, PICO present | `ok` |

`partial` is not a failure; it tells the caller that at least one appraisal is
evidence-limited.

## Study object

| Field | Type | Meaning |
|---|---|---|
| `study_id` | string | Input id or `S001`, `S002`, ... |
| `title` | string | Title or empty |
| `abstract` | string | Abstract or empty |
| `design` | object | `label`, `raw`, `source`, `confidence`, `evidence` |
| `text_source` | string | `full_text`, `sections`, `abstract`, `pdf`, `text_file` |
| `full_text_available` | bool | False for abstract-only |
| `text_chars` | int | Normalised character count |
| `domains` | array | One object per rubric domain |
| `reporting` | object | `items`, `reported_items`, `applicable_items`, `reporting_completeness`, `not_reported_items` |
| `directness` | object | `pico_available`, `facets`, `overall`, `score`, `question_coverage`, `rationale` |
| `precision` | object | `sample_size`, three `*_reported` booleans, `precision_judgment`, `rationale`, `evidence` |
| `applicability` | object | `judgment`, `rationale`, `setting_status` |
| `overall_risk_of_bias` | string | `low`/`some_concerns`/`high`/`unassessed` |
| `overall_confidence` | string | `high`/`moderate`/`low`/`very_low` |
| `confidence_rationale` | array | Rule trace |
| `domain_counts` | object | Counts per judgment for this study |
| `high_risk_domains` | array | Domains judged `high` |
| `not_reported_domains` | array | Domains judged `not_reported` |
| `not_reported` | array | `domain:*` and `reporting:*` items |
| `high_risk` | array | `domain:*` items only |
| `needs_review` | bool | True if high risk, NR domains, unknown design or abstract-only |
| `appraisal_mode` | string | `heuristic`, `mixed`, or `agent` |
| `warnings` | array | Text-source limitations |
| `agent_notes` | string | Optional; only with `--judgments` |

### Domain object

```json
{
  "domain": "missing_data",
  "question": "Were missing data handled without bias?",
  "judgment": "high",
  "rationale": "reported attrition/missingness of 30% (>=20%)",
  "rule_id": "ATTRITION_HIGH",
  "evidence": [
    {"quote": "30% of participants had missing outcome data",
     "offset": 301, "cue_offset": 301, "section": "Methods"}
  ],
  "not_reported_items": [],
  "cue": "high missing"
}
```

`judgment` is one of `low`, `some_concerns`, `high`, `not_reported`,
`not_applicable`. `rule_id` names the rule that fired (`LOW_STRONG`,
`SOME_WEAK`, `HIGH_NEG`, `CONFLICT`, `ATTRITION_*`, `AGENT`, `NR0`).

`not_reported_items` is non-empty only for `not_reported`.

### Reporting object

```json
{
  "items": [
    {"item": "sample_size", "label": "sample size", "status": "reported",
     "evidence": {"quote": "...", "section": "Methods", "offset": 120},
     "cue": "sample size"}
  ],
  "reported_items": 13,
  "applicable_items": 17,
  "reporting_completeness": 0.7647,
  "not_reported_items": ["data_availability"]
}
```

`status` is `reported` or `not_reported`; items are never marked `high` or
weighted. `reporting_completeness` is descriptive.

### Directness object

```json
{
  "pico_available": true,
  "facets": {
    "population": {"status": "match", "matched": ["adults", "hypertension"], "missing": [], "ratio": 1.0},
    "intervention": {"status": "match", "matched": ["drug x"], "missing": [], "ratio": 1.0},
    "comparator": {"status": "match", "matched": ["placebo"], "missing": [], "ratio": 1.0},
    "outcome": {"status": "match", "matched": ["systolic blood pressure"], "missing": [], "ratio": 1.0},
    "setting": {"status": "unknown", "matched": [], "missing": ["outpatient"], "ratio": 0.0}
  },
  "overall": "direct",
  "score": 1.0,
  "question_coverage": null,
  "rationale": "core facet statuses: population=match, intervention=match, outcome=match; score=1.00"
}
```

Without PICO, `facets` is empty and `question_coverage` is a 0–1 number.

### Precision object

```json
{
  "sample_size": 240,
  "confidence_interval_reported": true,
  "effect_estimate_reported": true,
  "p_value_reported": true,
  "precision_judgment": "adequate",
  "rationale": "sample size 240, effect estimate and 95% CI are reported",
  "evidence": [
    {"field": "sample_size", "value": "240 participants", "evidence": {"quote": "...", "section": "Methods"}}
  ]
}
```

### Counts object

```json
{
  "studies": 4,
  "full_text_studies": 3,
  "abstract_only_studies": 1,
  "designs": {"rct": 2, "cohort": 1, "systematic_review": 1},
  "domains_total": 22,
  "domain_judgments": {"low": 12, "some_concerns": 2, "high": 2, "not_reported": 6, "not_applicable": 0},
  "high_risk_studies": 1,
  "not_reported_studies": 3,
  "needs_review": 3,
  "agent_judgments_applied": 0
}
```

## Contract handling

- If `output_contract` is absent: `output_contract=null`,
  `contract_compliance.present=false`.
- If present: `output_contract` is the exact input object (no rewriting).
- Each contract key is filled from a result field of the same name, or through
  an alias (`status`, `studies`, `domain_summary`, `reporting_summary`,
  `directness_summary`, `precision_summary`, `applicability_summary`,
  `confidence_summary`, `not_reported`, `high_risk`, `evidence`, `uncertainty`,
  `counts`, `rubric`, `summary`, `notes`, `case_id`).
- Unknown keys become `null` and are listed in
  `contract_compliance.unmapped`.
- `required_fields`, `fields`, `properties` and `required` containers are read
  for key names but are not themselves copied.

## Artifacts

| File | Kind | Content |
|---|---|---|
| `result.json` | `application/json` | This object |
| `appraisal.csv` | `text/csv` | Long table: study, design, item type, item, judgment/status, section, quote |
| `appraisal.md` | `text/markdown` | Per-study domain tables and limits |
| `validation.json` | `application/json` | Only when `--report` is passed to `validate.py` |

Each artifact has a SHA-256 in `result.artifacts`. Validation fails if an
artifact is missing or its hash differs.

## Evidence object

```json
{
  "claim": "s2 missing_data = high",
  "source": "/input/case.json",
  "locator": "s2/missing_data@Methods+301",
  "quote": "30% of participants had missing outcome data"
}
```

Quotes are verbatim. The locator is informational; the validator re-reads the
source and checks the quote against the reconstructed text.

## What is deliberately absent

- No `quality_score`, `overall_score`, `star_rating`, `grade`, `impact_factor`,
  `journal_rank`, `citation_count`, or `acceptance_probability`.
- No numeric estimate of the probability that a study is correct.
- No invented sample size, effect, CI, p-value, or study design.
- No fabricated study, DOI, author, or journal.

If a caller's contract asks for a score, the key is set to `null` and listed in
`contract_compliance.unmapped`; the reason is in `scoring.reason`.

## Validation contract

`validate.py` checks:

1. `case_id`, `status`, study coverage exactly once, no duplicate ids.
2. Design label, judgment vocabulary, confidence vocabulary, appraisal mode.
3. Every `low`/`some_concerns`/`high` domain has evidence; every quote is a
   verbatim substring (or a `...`-truncated prefix) of the reconstructed text.
4. `not_reported_domains` and `high_risk_domains` match the domain array and
   are disjoint; the two top-level lists agree.
5. Reporting item counts and `reporting_completeness` arithmetic.
6. Domain counts and study counts match `result.counts`.
7. `numeric_quality_score` and `impact_factor` are null.
8. `output_contract` equals the input contract verbatim.
9. Source and artifact SHA-256.
10. No `status=ok` with zero studies.

Exit 0 with `ok:true` means no errors. Warnings are printed but do not fail.
