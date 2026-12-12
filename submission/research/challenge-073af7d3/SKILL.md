---
name: corpus-frontier-trend-analysis
description: Map themes, years, venues and methods in a finite paper corpus, then report emergence, decline, stability and method shifts with explicit corpus-scoped claims, representative works and gap signals. Counts are normalised to the supplied corpus; it never claims field-wide prevalence, citation coverage or a live database search. Use for research-frontier mapping, trend analysis and topic landscaping. Triggers include 研究前沿, 趋势分析, 主题演化, 方法变迁, 文献计量, 代表性工作, frontier, trend, emerging topic, method shift, corpus landscape.
---

# Corpus frontier and trend analysis

Turns a finite paper snapshot into a defensible trend map: themes, year counts,
venue and method distributions, emergence/decline/stability, representatives and
corpus gaps. Every claim carries `scope: "supplied corpus (...)"` and
`field_wide: false`.

> **Boundary statement.** A corpus of N papers is not the field. This Skill does
> not claim field-wide prevalence, global hotness, citation completeness or a live
> database search. All shares use the corpus as denominator.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies a finite paper set with title/abstract/year/venue and
asks for:

- themes or clusters;
- year-by-theme counts and growth/decline;
- venue or method distributions and shifts;
- representative works;
- frontier/gap signals;
- a bounded narrative of what changed in this corpus.

Not for: live bibliometrics, citation-network analysis, field-wide prevalence,
causal explanations of why a topic grew, or prediction of future output.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `topic`, `papers[]`, optional `themes[]`, `output_contract` |
| `/input/task.md` | no | instructions |
| `/input/**` | optional | full texts, though title/abstract suffice |

Paper fields: `paper_id`, `title`, `abstract`, `year`, `venue`, `method`,
`citations`, `doi`, `authors`, `keywords`, optional `theme`/`themes`.

Theme definitions:

```json
{"themes": [
  {"id": "soil-carbon", "label": "Biochar and soil carbon",
   "keywords": ["biochar", "soil organic carbon"]}]}
```

If no themes are supplied, the Skill derives up to six themes from content terms
with document frequency >= 2. If a paper matches none, its theme is
`unclassified` and status becomes `partial`.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | corpus, papers with theme assignment, themes, year counts, venues, methods, representatives, claims, counts, uncertainty |
| `trends.md` | readable report |
| `themes.csv` | theme size, share, first/last year, early/late counts, status |
| `theme_year_counts.csv` | year x theme counts + total + corpus share |
| `venues.csv` | venue distribution |
| `methods.csv` | method distribution + early/late delta |
| `representatives.csv` | earliest/latest/most cited per theme + rule |
| `claims.csv` | corpus-scoped claims with confidence and basis |
| `themes.json` | assignments and period split |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Analyse

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

### 2. Read the scope

Open `trends.md`. Confirm:

- corpus size and year span;
- early/late periods (halves of the observed year range);
- theme statuses (`emerging`, `declining`, `growing`, `stable`, `absent`,
  `unclassified`);
- every claim says "supplied corpus" and `field_wide: false`.

Do not rewrite a corpus claim as a field claim.

### 3. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator recomputes theme counts, year x theme cells, venue/method counts,
statuses and representative coverage, and rejects overclaiming language.

### 4. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

## Method and rubric

### Theme assignment

1. Explicit `theme`/`themes` matching a theme id or label → `basis: explicit`.
2. Otherwise keyword score over title (weight 2) and abstract+keywords (weight 1).
   Highest score wins; ties follow theme order.
3. No hit → `unclassified`, `basis: none`.

The assignment is one primary theme per paper; `themes_all` records ties. Counts
sum to the corpus.

### Period split

```
lo = min(year), hi = max(year)
mid = lo + (hi - lo) // 2
early = [lo, mid], late = [mid + 1, hi]
```

One-year corpora have early = late = that year; trend claims are then labelled
`partial`.

### Status rule

| Condition | Status |
|---|---|
| no papers | `absent` |
| early = 0 and late > 0 | `emerging` |
| early > 0 and late = 0 | `declining` |
| late < 0.5 x early | `declining` |
| late > 1.5 x early | `growing` |
| otherwise | `stable` |

This is a period-count heuristic. It is not a statistical trend test and does not
establish cause.

### Venue and method

- Venue counts use the supplied `venue` string; no venue normalisation beyond
  string identity.
- Method labels are lower-cased with spaces → underscores.
- Method shift is the largest absolute early/late delta; the claim names the
  method and both counts.

### Representatives

For each theme: earliest paper, latest paper, and most cited paper if numeric
citations exist. A paper can hold several criteria; `criterion` joins them with
` + `. The rule is stored verbatim with every row so the selection is not
citation-only and is reproducible.

### Claims

Each claim has:

```json
{"claim_id": "TC001", "text": "...", "metric": "theme_share",
 "value": {...}, "years": [...], "paper_ids": [...],
 "scope": "supplied corpus (12 papers, 2018-2025)",
 "field_wide": false, "kind": "corpus_trend | corpus_gap",
 "confidence": 0.8, "confidence_basis": ["..."]}
```

- `corpus_size`: 0.95.
- `theme_share`: 0.80 if >= 3 papers, else 0.55.
- `method_shift`: 0.75 if >= 4 papers, else 0.60.
- `corpus_gap`: 0.55.

A gap claim always says the gap is in the corpus, not evidence of absence from
the field. Confidence is heuristic, not a probability.

### Gaps

Gap signals are generated for:

- declining themes;
- themes with <= 1 paper.

They are labelled `kind: corpus_gap`. No external absence is claimed.

## Failure handling

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| no papers | `status: empty` |
| no themes supplied | derive up to six from frequent terms |
| paper matches no theme | `unclassified`, `partial`, uncertainty |
| fewer than two years | `partial`; no trend inference |
| missing year | excluded from year counts; uncertainty |
| citations as strings | not used for most-cited; no coercion |
| missing venue/method | `not_reported` category |
| contract unknown key | null placeholder + `unmapped` |

## Limits

- Corpus-scoped only; no field-wide denominator or citation coverage.
- Keyword theme assignment is shallow; no embeddings, no expert taxonomy.
- Period split is a simple half-split, not change-point detection.
- No statistical significance, forecast, or causal explanation.
- English/Chinese keyword matching; other languages need case-specific themes.
- No network, credentials, or official score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json`: 12 invented papers, 2018–2025, 3 themes.

| Theme | Papers | Early | Late | Status |
|---|---|---|---|---|
| soil-carbon | 6 | 3 | 3 | stable |
| machine-learning | 4 | 0 | 4 | emerging |
| isotope | 2 | 2 | 0 | declining |

Method shift: `ml_model` 0 → 4. One `corpus_gap` claim for isotope. Seven
representatives. Every claim is corpus-scoped. See `examples/expected.md`.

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
