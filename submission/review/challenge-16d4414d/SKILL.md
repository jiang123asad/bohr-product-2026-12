---
name: cross-section-consistency-review
description: Check whether a manuscript's abstract, methods, results, discussion and conclusion tell the same story — inconsistent numbers, direction changes, universal claims beyond the evidence, certainty escalation, causal language without mechanism evidence, unmeasured outcomes, policy overreach, sample-size mismatches and missing sections. Returns located issues, section quotes and concrete corrections. Use for argument consistency, overclaim checks and cross-section audits. Triggers include 前后一致, 论证一致性, 摘要与结果不符, 过度推断, 因果表述, 结论外推, 数字不一致, consistency, overclaim, cross-section, causal language.
---

# Cross-section argument consistency review

Compares what a manuscript says in its **abstract, methods, results, discussion
and conclusion**. It looks for the failure modes that survive a methods review:
the abstract reports 18% while the results report 15%, the conclusion says
"universally" from one site, the discussion uses causal language with no
mechanism test, or the conclusion claims an outcome the results never measured.

> **Boundary statement.** This is an internal-consistency review, not fact
> checking against external literature, not a statistical re-analysis, and not a
> judgement of novelty or importance. Every issue is tied to quoted manuscript
> sentences and a locator.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies a multi-section manuscript and asks:

- whether the abstract/conclusion match the results;
- whether the claims are stronger than the evidence;
- whether numbers, direction or sample sizes disagree across sections;
- whether causal or universal language is justified;
- for a correction list.

Not for: citation checking (`challenge-cbe96f01`), statistics review
(`challenge-9e7302fd`), external fact checking, or peer-review decisions.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `manuscript`, optional `output_contract` |
| `/input/task.md` | no | instructions |
| files under `/input/**` | optional | manuscript full text |

Manuscript: `title`, `text` / `fulltext` / `sections` (dict or list) / `path`.
Headings are mapped to canonical sections: abstract, introduction, methods,
results, discussion, conclusion.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | sections, claims, issues, checks, severity counts, overall |
| `consistency_report.md` | readable report with quotes and corrections |
| `issues.csv` | id, type, severity, sections, locator, quote, finding, correction |
| `sections.csv` | section map: sentences, words, numbers, universal/causal/certainty counts |
| `claims.csv` | claim inventory with type, direction, numbers, locator |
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

### 2. Read the section map first

Open `consistency_report.md`:

- which sections were found and which are missing;
- how many numbers/universal/causal/certainty sentences each contains;
- the cross-section checks (`pass`/`fail`/`not_applicable`);
- every issue with the exact quotes from both sections.

### 3. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator re-parses the manuscript, resolves every quote locator, checks
verbatim text, re-checks type-specific cues (universal/causal/certainty/policy),
recomputes severity counts and overall, and rejects fabricated percentages.

### 4. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

## Method and rubric

### Section map

`# Heading` blocks are grouped into canonical sections. If the manuscript has no
headings, the whole text becomes `body`; the missing core sections are reported.

### Claim inventory

Every sentence in abstract/results/discussion/conclusion is tagged:

- `numeric` (contains `%`), `universal`, `causal`, `certainty`, `hedged`,
  `recommendation`, or `descriptive`;
- direction: increase / decrease / null / unknown;
- numbers with outcome phrases (soil organic carbon, soil carbon, DOC, leaching,
  degradation, respiration).

### Checks and issue types

| Check | Issue type | Severity |
|---|---|---|
| abstract % vs results % for the same outcome | `inconsistent_number` | high |
| discussion % absent from results | `number_not_in_results` | high |
| abstract universal claim vs limited/null result | `scope_contradiction` | high |
| conclusion universal beyond evidence | `overgeneralization` | high |
| conclusion application recommendation | `policy_overreach` | medium |
| "proves/demonstrates" in abstract/conclusion | `certainty_overclaim` | high (abstract) / medium (conclusion) |
| causal verb in discussion/conclusion, no mechanism in results | `causal_language` | medium |
| outcome claimed but not measured in results | `unmeasured_outcome` | high |
| methods n vs results n | `sample_size_mismatch` | medium |
| core section absent | `missing_section` | medium |

Each issue stores **all** involved quotes:

```json
{"issue_id": "C001", "type": "inconsistent_number", "severity": "high",
 "sections": ["abstract", "results"],
 "quotes": [{"section": "abstract", "locator": "...", "text": "..."},
            {"section": "results", "locator": "...", "text": "..."}],
 "finding": "...", "correction": "...", "confidence": 0.9,
 "confidence_basis": ["quoted manuscript sentences"]}
```

### Severity

`high` if any high; else `medium` if any medium; else `low`; `none` if no issue.
`status` is `partial` whenever an issue exists.

### Corrections

Every issue has a concrete correction, e.g. "use the results value in the
abstract", "limit the conclusion to the studied system", "replace certainty
language with the strength of evidence actually reported".

## Failure handling

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No text | `status: empty` |
| No headings | whole text as `body`; missing sections flagged |
| Missing core section | medium `missing_section`; no invented content |
| Abstract/conclusion has no number | number checks skipped |
| Number metric unspecified | discussion value compared with any result %; if absent → `number_not_in_results` |
| Results explicitly say "not measured" | `unmeasured_outcome` still fires |
| Quote locator cannot resolve | validator error |
| Fabricated percentage | validator error |
| Contract unknown key | null placeholder + `unmapped` |

## Limits

- Internal consistency only; no external fact/citation check.
- Cue-based, not formal argumentation mining.
- A missing section may be a formatting choice; flagged, not assumed.
- No statistical re-analysis, no causal inference, no novelty/importance judgement.
- English/Chinese cues; other languages need case-specific patterns.
- No official score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json` + `examples/fixtures/manuscript.md`: a one-site biochar
trial whose abstract reports 18%, results 15%, and conclusion claims universal
reversal of degradation.

| ID | Type | Severity | Finding |
|---|---|---|---|
| C001 | inconsistent_number | high | abstract 18% vs results 15% |
| C002 | number_not_in_results | high | discussion repeats 18% |
| C003 | scope_contradiction | high | "all soils" vs subsoil null |
| C004 | overgeneralization | high | conclusion "universally" |
| C005 | policy_overreach | medium | "should be applied to all soils" |
| C006 | certainty_overclaim | high | abstract "proves" |
| C007–C008 | causal_language | medium | "drives"/"reverses" without mechanism |
| C009–C010 | unmeasured_outcome | high | degradation not measured |

Overall `high`; 10 issues. See `examples/expected.md`.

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
examples/fixtures/manuscript.md
examples/expected.md
```

Version 1.0.0. Python 3.10+; standard library only.
