---
name: methods-statistics-review
description: Review the methods and statistics of a supplied manuscript — identify the design, sample size, randomization, blinding, missing-data handling, statistical tests and assumptions, effect sizes, confidence intervals, multiplicity and reporting validity. Returns located issues with severity, quote and a concrete recommendation, plus a domain checklist and a statistics inventory. Use for methods review, statistical reporting checks and reproducibility screening. Triggers include 方法学审查, 统计审查, 样本量, 随机化, 盲法, 缺失数据, 多重比较, 效应量, 置信区间, methods review, statistical review, risk of bias, reporting quality.
---

# Methods and statistics review

Reviews what the manuscript **reports** about its design and analysis. It
inventories design, sample size, randomization, blinding, missing data, tests,
p-values, effect sizes and intervals; checks assumptions, multiplicity and
reporting validity; and returns located issues with severity and a concrete
recommendation.

> **Boundary statement.** This is a reporting review, not a re-analysis. No raw
> data or code is used, no p-value is recomputed, and absence of a statement is
> not proof that an analysis was not done. It is not a full CONSORT/STROBE/
> ROBINS-I appraisal and not a judgement of scientific importance.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies a manuscript (or its methods/results sections) and
asks for:

- a methods/statistics audit;
- missing reporting elements;
- sample-size, randomization, blinding or missing-data concerns;
- statistical test/assumption/multiplicity/effect-size checks;
- a located issue list with severity.

Not for: data re-analysis, power calculation from raw data, fraud detection,
clinical guideline grading, or peer-review decisions.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `manuscript`, optional `output_contract` |
| `/input/task.md` | no | instructions |
| files under `/input/**` | optional | manuscript full text |

Manuscript: `title`, `text` / `fulltext` / `sections` (dict or list) / `path`.
Sections are turned into `# Heading` blocks so locators carry the section name.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | design, sample sizes, tests, issues, checklist, statistics inventory with CI levels, reporting facets, severity, overall, task scope and unchecked sources |
| `methods_report.md` | readable report |
| `issues.csv` | id, domain, severity, locator, quote, finding, recommendation, confidence |
| `checklist.csv` | 9 domains with pass/concern/not_reported/not_applicable |
| `stats_inventory.csv` | each statistical sentence: tests, p-values, effect size, CI, explicit 90/95/99% CI level and assumptions |
| `validation.json` | after validation |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Review

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

### 2. Read the issue list

Open `methods_report.md` and `issues.csv`. For each issue check:

- `domain` and `severity`;
- a real `locator` and the exact `quote` (or no locator when the problem is
  "not reported");
- a concrete `recommendation`, not just "improve methods".

Check `checklist.csv` for domains that passed, were not reported, or do not apply.

### 3. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator re-reads the manuscript, resolves every issue locator, verifies
quotes, checks severity counts/overall, confirms each checklist concern has an
issue, rejects p-values or test names not present in the text, and independently
checks explicit CI levels and reporting-facet locators.

### 4. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

## Method and rubric

### Design detection

Patterns: meta-analysis/systematic review, randomized controlled trial/field
experiment, cohort, case-control, cross-sectional/survey, field experiment,
laboratory experiment/incubation, simulation, qualitative. Current-study Methods
statements (`we conducted`/`this study`) take priority over background mentions.

### Sample size

Patterns: `n = 24`, `24 plots/participants/patients/samples/studies/sites/animals/fields/...`.
If none → medium issue. If minimum independent n < 3 → high issue at the exact
sentence. Technical/analytical replicate counts are collected but excluded from
that minimum; they are not independent sample units.

### Randomization

- "randomly assigned/allocated", "randomization" → pass.
- "not randomized", "non-random" → high issue.
- experimental design without a randomization statement → medium issue.

### Blinding

- blinding/masked/sham reported → pass; "not blinded"/"open-label" → medium.
- intervention experiment without a blinding statement → medium issue.
- not applicable for observational/qualitative designs.

### Missing data

- "no missing"/"complete data" → pass.
- multiple imputation/other stated non-negated handling → pass.
- missing/excluded/withdrawal mentioned without a handling method → low issue.
- no statement → medium issue.

### Statistics

Inventory every sentence with a test, p-value, effect size or CI.

| Check | Severity |
|---|---|
| p-value without a named test | medium |
| named test without assumption check | low |
| no test/p-value/effect size at all | medium |
| operator-aware impossible p (e.g. p=0.000, p>1, p<0) | high |
| significance without that outcome's own effect size | medium |
| effect size without that outcome's own CI | low |
| same additive estimate has a 95% CI excluding 0 but exact p > 0.05 | medium, conservative manual consistency review |

Assumption cues: normality, homogeneity, equal variance, independence, Shapiro,
Levene, Bartlett, residual diagnostics, overdispersion, proportional hazards.
P-value operators are preserved and validated; `p < 1.2` is not treated as an
impossible equality, while `p = 0.000` remains high. Explicit 90%, 95%, 99% (and
other numeric) CI levels are inventoried in `ci_levels`. Effect size, CI and
assumption completeness are evaluated in each local outcome/result context:
Outcome A's complete result cannot clear Outcome B. A generic Methods assumption
statement can apply study-wide; an Outcome A result-statement assumption cannot.

For the CI/p cue, the reviewer requires one unambiguous additive estimate, one
bounded 95% CI and one exact p-value in the same local scope, with the estimate
inside its interval. It skips one-sided/resampling/Bayesian wording and asks for
manual verification rather than declaring a proven error or recomputing p.

### Reporting coverage facets

`reporting_facets` records whether a sample-size basis (calculation, power or
anticipated effect) and variable definitions (operational definition, measurement
or coding) are present, with locators when found. These are presence-only coverage
facets, not claims that every variable was adequately defined; a missing facet does
not create an issue by itself, so a clean RCT can remain `ok` with zero issues.

### Multiplicity

If multiple outcomes/comparisons are mentioned and no correction cue
(Bonferroni/Holm/Benjamini-Hochberg/FDR/multiplicity/adjusted p) exists → medium.
`No Bonferroni` and unadjusted p-values are explicit negations, not correction cues.

### Design-specific

- Observational design without confounding adjustment → medium.
- Meta-analysis without heterogeneity/publication-bias reporting → medium.

### Checklist

Nine domains: design, sample_size, randomization, blinding, missing_data,
statistics, multiplicity, effect_size, reporting.

Status: `pass`, `concern`, `not_reported`, `not_applicable`. Every `concern` must
have at least one issue in the same domain; validator enforces this. Statistics or
reporting cannot remain `concern` without their own issue, and unrelated issues do
not make reporting concerning.

### Overall severity

`not_assessable` if no text; otherwise `high` if any high, else `medium` if any
medium, else `low` (including a zero-issue clean review). `status` is `partial`
whenever an issue or unchecked source exists, and `ok` for a clean reviewed text.

## Failure handling

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No manuscript text and no failed declared source | `status: empty` |
| Declared `missing.pdf`/unreadable source | `status: partial`; source and manuscript `not_checked` |
| Design not stated | medium issue; checklist not reported |
| No sample size | medium issue; no invented n |
| No statistical reporting | medium issue; no invented test |
| Not-reported issue | no locator, no quote; high severity requires a locator |
| Locator cannot resolve | validator error |
| p-value/test not in text | validator error |
| Contract known alias | actual mapped value written under the alias |
| Contract unknown key | null placeholder + `unmapped` |

## Limits

- Reporting review only; no raw data, code, or re-analysis.
- Cue-based, not a full CONSORT/STROBE/ROBINS-I appraisal.
- Absence of reporting is flagged, not assumed to be misconduct.
- No power calculation, no p-value recomputation, no fraud detection.
- No judgement of novelty, importance or ethics.
- English/Chinese cues; other languages need case-specific patterns.
- No official score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json` + `examples/fixtures/manuscript.md`: a randomized field
experiment with 24 plots and a second `n = 2` experiment reporting `p = 0.000`.

| ID | Domain | Severity | Finding |
|---|---|---|---|
| M001 | sample_size | high | reported n = 2 is too small |
| M002 | blinding | medium | not reported |
| M003 | missing_data | medium | not reported |
| M004 | statistics | low | t-tests without assumption checks |
| M005 | reporting | high | impossible p = 0.000 |
| M006 | effect_size | medium | significance without effect size |
| M007 | multiplicity | medium | five outcomes, no correction |

Overall `high`; 2 high, 4 medium, 1 low. See `examples/expected.md`.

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
examples/task.md
examples/fixtures/manuscript.md
examples/expected.md
```

Version 1.2.0. Python 3.10+; standard library only.
