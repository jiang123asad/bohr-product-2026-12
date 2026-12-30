---
name: cross-section-consistency-review
description: Audit a manuscript's argument chain and cross-section consistency — map summary claims to verbatim evidence, check aim delivery, numbers, direction, scope, certainty, causal language, statistical wording and missing sections, then separate confirmed issues from unresolved review gaps. Returns located dual-section quotes, concrete corrections, claim-evidence links and contract checks. Use for argument consistency, claim-evidence alignment, overclaim checks and cross-section audits. Triggers include 前后一致, 论证一致性, 论点证据, 摘要与结果不符, 过度推断, 因果表述, 结论外推, 数字不一致, 假设情形, consistency, overclaim, cross-section, claim-evidence, causal language.
---

# Argument consistency and claim–evidence review

Compares what a manuscript says in its **abstract, introduction, methods,
results, discussion and conclusion**, and records how each summary claim maps
to candidate evidence. It detects the failure modes that survive a methods
review: abstract 18% vs results 15%, a conclusion stronger than a limited
finding, a claim whose outcome was never measured, a direction reversal, a
significance statement contradicted by its p-value, or an aim promised in the
introduction but absent from the results.

> **Boundary statement.** This is a manuscript-internal argument review, not a
> live literature search, citation-entailment audit, raw-data re-analysis or
> judgement of novelty/importance. Every confirmed issue is tied to quoted
> manuscript sentences and a locator. Unconfirmed links stay in `review_gaps`
> and `not_checked`; they are never promoted to issues.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`,
`/skills/weekly-skill/scripts/validate.py`, and
`/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies a multi-section manuscript and asks:

- whether abstract/conclusion claims match the results and the stated aims;
- whether each claim has a traceable evidence sentence;
- whether numbers, direction, significance or sample sizes disagree;
- whether universal, certainty, causal or policy language is justified;
- for a correction list and an explicit list of unresolved/unchecked items.

Not for: live citation support checking, raw-data statistics, peer-review
decisions, or novelty/importance judgement.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `manuscript`, optional `output_contract` |
| `/input/task.md` | no | instructions and case-specific review facets |
| files under `/input/**` | optional | manuscript full text |

Manuscript: `title`, `text` / `fulltext` / `sections` (dict or list) / `path`.
Headings are mapped to canonical sections: abstract, introduction, methods,
results, discussion, conclusion. Numbered headings and common Chinese headings
are recognised.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | sections, claims, issues, claim-evidence links, aims, checks, gaps, contract audit |
| `consistency_report.md` | readable report with quotes, corrections, ledger and gaps |
| `issues.csv` | id, type, severity, sections, locator, quote, finding, correction |
| `sections.csv` | section map: sentences, words, numbers, cue counts |
| `claims.csv` | claim inventory with type, direction, quantities, locator |
| `claim_evidence.csv` | one row per summary claim → candidate evidence sentence |
| `aims.csv` | introduction aims and whether a results/discussion sentence addresses them |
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

### 2. Read the map and the gaps before the issue list

Open `consistency_report.md` and `claim_evidence.csv`:

- which sections were found and which are missing;
- the four deterministic checks (`pass`/`fail`/`not_applicable`);
- **claim–evidence ledger**: `supported`, `partially_supported`,
  `contradicted`, `not_found`, `unverified`, `assumption`;
- **aim coverage**: `addressed` / `not_addressed`;
- **review gaps**: unresolved links that are *not* confirmed issues;
- **issues** with exact quotes from both sections and a concrete correction.

Treat the script as a conservative screening layer. Read the supplied
`task.md` and the actual manuscript; confirm each issue against the quoted
sentence, and do not turn a `not_found` lexical gap into a defect without
manual evidence.

### 3. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator re-parses the manuscript, resolves every quote and claim link,
checks verbatim text, re-checks cue families, recomputes severity/overall,
checks contract fields are materialised, and rejects fabricated percentages.

### 4. Self-test and clean control

```bash
python /skills/weekly-skill/scripts/selftest.py
```

Runs a seeded synthetic inconsistency case, a clean synthetic control (which
must return `status: ok`, zero issues and no review gaps), and an adversarial
direction/statistical/contract regression.

## Method and rubric

### Section map

`# Heading` blocks, numbered headings and common Chinese headings are grouped
into canonical sections. If the manuscript has no headings, the whole text
becomes `body`; missing core sections are reported.

### Claim inventory

Every sentence in abstract/results/discussion/conclusion is tagged as
`numeric`, `universal`, `causal`, `certainty`, `hedged`, `recommendation` or
`descriptive`; direction; percentages and other quantities; and whether it is
an explicit hypothesis or attributed to prior work.

### Claim–evidence ledger

For each abstract/discussion/conclusion claim, the engine ranks results
sentences (and methods sentences for design descriptions) by topic-term and
bigram overlap, label agreement and direction agreement.

| Status | Meaning |
|---|---|
| `supported` | strong lexical/topic overlap and, if numeric, the same value |
| `partially_supported` | topic overlap but scope, certainty or coverage is incomplete |
| `contradicted` | same-label value, direction or explicit denial conflicts |
| `not_found` | no candidate sentence shares enough terms; may be a wording gap |
| `unverified` | candidate exists but cannot be checked from supplied text |
| `assumption` | explicit hypothesis/illustration; excluded from factual support |

A lexical link is a candidate, not a proof of entailment. `not_found` and
`assumption` rows are never automatically converted into issues.

### Aim coverage

Introduction sentences containing an explicit aim/objective/test/hypothesis
cue are matched to results/discussion sentences. A low-overlap aim is
`not_addressed` and goes to `review_gaps`, not `issues`.

### Checks and issue types

| Check / issue type | Severity | Trigger |
|---|---|---|
| `inconsistent_number` | high | same-label percentage, p-value, effect measure or percentage-point conflict across sections |
| `number_not_in_results` | high | discussion repeats an unspecified percentage absent from the topic-matched results sentence |
| `direction_mismatch` | high | summary/discussion and matched results reverse direction or claim an effect where results are null |
| `statistical_inconsistency` | high | significance wording clashes with an exact p-value, or abstract significance conflicts with a matched non-significant result |
| `scope_contradiction` | high | abstract universal claim vs limited/null results |
| `overgeneralization` | high/medium | universal claim beyond reported scope (conclusion high, abstract medium) |
| `policy_overreach` | medium | conclusion makes an untested application recommendation |
| `certainty_overclaim` | high/medium | "proves/demonstrates" in abstract (high) or conclusion (medium) |
| `causal_language` | medium | causal verb in discussion/conclusion with no mechanism result |
| `unmeasured_outcome` | high | claimed outcome is absent or explicitly not measured in results |
| `sample_size_mismatch` | medium | methods and results report disjoint `n` values |
| `missing_section` | medium | a core section is absent |

Guards:

- explicit hypothesis/illustration sentences (`if ...`, `hypothetical`,
  `假设`) are not treated as factual overclaims;
- prior-work attribution without a current-study cue (`previous studies
  show ...`) is not treated as the authors' causal claim;
- `assumption` links are excluded from support counts.

### Severity and status

`high` if any high; else `medium` if any medium; else `low`; else `none`.
`status` is `partial` when there is an issue or a `review_gaps` entry; `ok`
only for a clean reviewed manuscript; `empty` if no text; `error` for invalid
input.

### Output contract self-check

The original `output_contract` is preserved verbatim. Known aliases
(`report → issues`, `findings → issues`, `claim_evidence`, etc.) are
materialised as real keys with real values. Every contract key is listed in
`contract_compliance.checks` with `status`, `type`, `non_empty`; unknown keys
get `null` and appear in `unmapped`. `contract_compliance.complete` means every
requested key exists in `result.json`; `all_non_empty` is stricter.

## Failure handling

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No text | `status: empty`; no invented sections |
| No headings | whole text as `body`; missing sections flagged |
| Missing core section | medium `missing_section`; no invented content |
| Abstract/conclusion has no number | number checks skipped |
| Number metric unspecified | compared only to a topically overlapping result sentence |
| Results explicitly say "not measured" | `unmeasured_outcome` issue; claim link `not_found` |
| Aim not matched | `review_gaps`, not an issue |
| Unsupported claim link without an issue | `review_gaps`, status `partial` |
| Hypothesis or prior-work attribution | excluded from overclaim/causal triggers |
| Unreadable/truncated source | recorded in `sources`/`not_checked`; no invented content |
| Quote locator cannot resolve | validator error |
| Fabricated percentage | validator error |
| Contract unknown key | `null` + `unmapped`; `complete` only checks key presence |

## Limits

- Internal manuscript arguments only; no external fact/citation verification.
- Claim links use lexical/bigram overlap and cues, not semantic entailment.
- A missing section or unmatched aim may be a wording/format choice; flagged
  for review, not assumed to be misconduct.
- No raw-data re-analysis, p-value recomputation, novelty or ethics judgement.
- English/Chinese cues; other languages need case-specific patterns.
- No official score.

## Minimal examples (synthetic — not formal case answers)

`examples/mini_case.json` + `examples/fixtures/manuscript.md`: a one-site
biochar trial whose abstract reports 18%, results 15%, and conclusion claims
universal reversal of degradation. It yields 10 issues (7 high, 3 medium) and
claim links that correctly mark the 18% claim `contradicted` and the
degradation claim `not_found` (results say not measured).

`examples/mini_clean_case.json` + `examples/fixtures/clean_manuscript.md`: a
matched walking-program trial with consistent values and a single-site limit.
It yields `status: ok`, 0 issues, 1 addressed aim and 0 review gaps.

## Files

```
SKILL.md
scripts/run.py
scripts/validate.py
scripts/selftest.py
scripts/skillkit.py
scripts/argue.py
references/method.md
references/output-contract.md
references/failure-modes.md
examples/mini_case.json
examples/mini_clean_case.json
examples/fixtures/manuscript.md
examples/fixtures/clean_manuscript.md
examples/expected.md
```

Version 1.1.0. Python 3.10+; standard library only.
