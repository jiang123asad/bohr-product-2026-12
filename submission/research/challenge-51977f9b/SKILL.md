---
name: snapshot-systematic-review
description: Run a protocol-like systematic review over a finite supplied record snapshot — clause-level eligibility criteria, a supplied search log, deduplication, title/abstract and full-text screening with per-record reasons, reconciled PRISMA-like counts, an extraction table, risk-of-bias appraisal, and a vote-count synthesis. It never claims a live database search or dual human screening. Use for PRISMA-style reviews, evidence maps and screening audits on a fixed corpus. Triggers include 系统性文献综述, 纳排标准, 筛选记录, PRISMA, 质量评价, 偏倚风险, 证据表, systematic review, screening log, risk of bias, PRISMA flow.
---

# Snapshot systematic review

A protocol-like workflow over **one finite snapshot**. It makes the review
auditable: criteria are clauses, every exclusion has a reason and locator, the
PRISMA-like counts reconcile, included studies get an extraction row and a
risk-of-bias row, and the synthesis is a vote count — not a meta-analysis.

> **Boundary statement.** This Skill does not execute a live database search and
> does not perform dual human screening. Supplied labels are recorded as
> `label_source: supplied`. The `live_search` and `dual_human_screening` fields
> are always `false`.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies:

- a review question and eligibility criteria (or material to clause them);
- a finite record set (title/abstract, sometimes full text);
- optionally a search log that the organiser already ran;
- a request for screening records, PRISMA-like counts, an evidence table, a
  quality/risk-of-bias appraisal and a bounded synthesis.

Typical requests: "screen these records against the criteria", "build the PRISMA
flow", "extract the included studies", "appraise risk of bias", "summarise the
included evidence without overclaiming".

Do not use for: live search, meta-analysis/pooling, GRADE certainty, or a claim of
exhaustive field coverage. This Skill cannot replace a second human reviewer.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `review_question`, `criteria`, `records[]`, optional `search_log`, `snapshot_date`, `output_contract` |
| `/input/task.md` | no | instructions |
| files under `/input/**` | optional | full text when `fulltext_path`/`path` is supplied |

Record fields: `record_id`, `title`, `abstract`, `year`, `doi`, `authors`,
`venue`, `design`, `fulltext` or `fulltext_path`, `fulltext_available`,
`sample_size`, `population`, `intervention`, `comparator`, `outcome`, `effect`,
optional `direction`, optional `screening_label`/`screening_reason`.

Criteria shape:

```json
{"include": [
  {"id":"I1","dimension":"population","text":"...","terms":["temperate","cropland"]},
  {"id":"I5","dimension":"year","text":"2018+","min_year":2018}],
 "exclude": [
  {"id":"E1","dimension":"design","text":"...","terms":["incubation"]}]}
```

## Outputs

| File | Purpose |
|---|---|
| `result.json` | protocol, screening, included/excluded, PRISMA, extraction, risk of bias, claims, counts, uncertainty, contract echo |
| `protocol.md` / `synthesis.md` | readable protocol, flow, tables and synthesis |
| `protocol.json` | machine-readable protocol |
| `search_log.csv` | the supplied search log, marked `supplied: true` |
| `screening.csv` | one row per record: TA decision/reason, FT decision/reason, final |
| `prisma_flow.json` | counts, reason breakdown, reconciliation |
| `extraction.csv` | one row per included study |
| `risk_of_bias.csv` | one row per included study, six domains + overall |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Run the snapshot review

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

This normalises criteria, deduplicates, screens in two stages, reconciles the
flow, extracts included studies, appraises risk of bias and writes the synthesis.

### 2. Review the screening and flow

Read `/app/output/protocol.md` and `screening.csv`:

- every exclusion has `ta_reason_code` or `ft_reason_code` and a locator;
- `prisma_flow.json.reconciliation` must show PASS for all three equations;
- `extraction.csv` covers exactly the included ids;
- `risk_of_bias.csv` covers exactly the included ids.

The Skill has no hidden human labels. If a label was supplied, it is marked
`label_source: supplied`, not presented as an independent screen.

### 3. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator independently reconciles counts, checks record coverage, checks
that each included study satisfies the intervention/outcome criteria, checks
risk-of-bias vocabulary/locators, and verifies the snapshot-only flags.

### 4. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

## Method and rubric

### Protocol

- `review_question` from the case; if absent, a documented fallback.
- Criteria are clause objects with `id`, `dimension`, `text`, `terms`,
  `min_year`/`max_year`, `languages`.
- Search log: every supplied row is copied with `supplied: true`. If absent, one
  row says `source: supplied snapshot`, `note: no live database search was
  executed`.
- Stages: deduplication → title/abstract → full text → extraction → risk of bias
  → synthesis.

### Deduplication

- Same normalised DOI → one work.
- Same normalised title + year → one work.
- Canonical = first in input order; later records get `ta_decision: duplicate`,
  `stage: deduplication`, `final_decision: exclude`. They remain in
  `screening.csv`; they are not deleted.

### Screening

Exclusion criteria are evaluated first. A matching exclusion term produces
`exclude` with the criterion id.

Then each inclusion criterion is evaluated:

- `population`, `intervention`, `outcome`, `design`, `general`: any supplied term
  present in title+abstract;
- `year`: `min_year`/`max_year`;
- `language`: declared language in allowed list (unknown does not fail silently;
  it is recorded as `not stated`).

Decision:

| Condition | Decision |
|---|---|
| any exclusion criterion matched | `exclude` + `E#` |
| an inclusion criterion failed | `exclude` + `I#_not_met` |
| title and abstract empty | `maybe` + `insufficient_info` |
| all inclusion criteria matched | `include` + `all_criteria_met` |
| supplied label | that label, `label_source: supplied` |

Full text: only TA-included records are assessed. If `fulltext_available` is
false → `exclude` at full text with `fulltext_not_available`. If full text is
available, the criteria are re-checked against title+full text; a failure excludes
with the same criterion id.

Every exclusion has `locator` `R###-title-abstract` (or `#title`) and a reason
sentence. `maybe` is not treated as included.

### PRISMA-like flow

```
identified = duplicates_removed + screened
screened = excluded_title_abstract + fulltext_assessed
fulltext_assessed = excluded_fulltext + included
```

`prisma_flow.json` stores both the counts and the computed `reconciliation`;
`flow_reconciled` is true only when all three match.

### Extraction

One row per included study: design, population, intervention, comparator,
outcome, sample size, effect. Missing values are `not_reported`; no value is
copied from another study or invented. Intervention falls back to `biochar` only
when that word appears in the record text; otherwise `not_reported`.

### Risk of bias

Six domains: selection, performance, detection, attrition, reporting, other.
Each gets `low`, `some_concerns`, `high` or `unclear`, plus a `basis` sentence
and a real locator (or `#title-abstract` when nothing is reported).

Cue logic (first match wins):

| Domain | Low cue | Concern cue |
|---|---|---|
| selection | randomized/allocation concealment | not randomized/convenience |
| performance | double-blind/sham | not blinded/open-label |
| detection | blinded outcome/objective measurement | unblinded/self-report |
| attrition | no missing/complete data | missing/lost to follow-up/withdrawal |
| reporting | pre-registered/protocol | selective reporting |
| other | no conflict/no funding | funded by/conflict of interest |

Overall: `high` if any domain high; `some_concerns` if any concern or a mix of low
and unclear; `low` only if all low; otherwise `unclear`. A meta-analysis gets an
explicit `unclear` note that AMSTAR-style appraisal was not performed.

### Synthesis

Group included studies by declared outcome. Count directions
(`increase`/`decrease`/`no_effect`/`unclear`/`mixed`) from the explicit direction
or the abstract/full-text cues (null cues first). The claim says "N included
studies report directions {...}; this is a vote count, not a pooled effect." No
meta-analysis, no pooled CI, no GRADE certainty.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No records | `status: empty` |
| No included studies | one gap claim; `partial` |
| PRISMA counts do not reconcile | `flow_reconciled: false`, uncertainty, `partial` |
| Full text missing | `fulltext_not_available` exclusion, not silent inclusion |
| Full text unreadable | treated as unavailable; reason recorded |
| Title/abstract missing | `maybe/insufficient_info`, not an automatic include |
| Supplied screening label | recorded as supplied, not human dual screening |
| Duplicate DOI/title+year | one canonical, duplicates retained in screening |
| Outcome/effect missing | `not_reported` in extraction |
| Contract unknown key | null placeholder + `unmapped` |

## Limits

- One finite snapshot; no live search, database counts, or exhaustive retrieval.
- Rule-based screening, not human review; supplied labels are not a second
  reviewer.
- No meta-analysis, pooled effect, heterogeneity statistic or GRADE certainty.
- Risk-of-bias appraisal uses reported text cues; it is not a full Cochrane/
  ROBINS-I assessment.
- English/Chinese term matching; other languages may need case-specific terms.
- No network, credentials, or official score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json` has 10 invented records and explicit criteria.
Expected:

- duplicates removed 1 (R009, same DOI as R001);
- screened 9; excluded at title/abstract 4 (R003 incubation, R005 review,
  R006 leaching outcome, R008 pre-2018);
- full text assessed 5; excluded at full text 1 (R007, no full text);
- included 4: R001, R002, R004, R010;
- extraction and risk-of-bias tables cover those 4;
- synthesis vote count: 2 increase, 1 mixed, 1 no effect;
- `live_search: false`, `dual_human_screening: false`, counts reconcile.

See `examples/expected.md`.

## Files

```
SKILL.md
scripts/run.py
scripts/validate.py
scripts/selftest.py
scripts/skillkit.py
references/method.md
references/output-contract.md
references/failure-modes.md
examples/mini_case.json
examples/expected.md
```

Version 1.0.0. Python 3.10+; standard library only.
