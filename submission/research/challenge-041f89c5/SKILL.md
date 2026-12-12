---
name: scoped-topic-novelty-assessment
description: Decompose a research proposal into claims, compare each claim with a supplied prior-work corpus, list shared terms and differences, and return claim-level and project-level novelty verdicts (novel, incremental, not_novel, unclear) with confidence, scope and missing-evidence notes. Novelty is relative to the supplied corpus; it never claims global novelty or runs a live search. Use for proposal novelty checks, related-work positioning and contribution audits. Triggers include 新颖性, 创新点, 选题评估, 与已有工作区别, 贡献度, novelty, prior art, contribution, positioning, incremental.
---

# Scoped topic and novelty assessment

Assesses a proposal against **a supplied prior-work corpus**. The output is a
scoped verdict, not a global novelty certificate.

> **Boundary statement.** `global_novelty_claim` is always `false` and
> `live_search` is always `false`. "Novel" means "no close prior was found in
> this corpus", not "no one has done this". Missing evidence is reported, not
> filled with confident prose.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies:

- a proposal/manuscript with a title, abstract and claims/contributions;
- a finite list of prior works with title/abstract and optionally claims;
- a request to judge whether the contribution is new, incremental or already
  covered, and to explain the difference.

Typical requests: "check the novelty of this proposal", "position it against
these papers", "which claims are incremental", "what is missing to support the
novelty claim".

Not for: live prior-art search, patentability, legal novelty, peer review, or a
judgement of scientific quality/feasibility.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `proposal`, `prior_work[]`, optional `output_contract` |
| `/input/task.md` | no | instructions |

Proposal fields: `title`, `abstract`, `claims[]` (string or
`{claim_id, text, type}`), `methods`, `data`, `context`, `evaluation_plan`,
`evidence[]` (`{claim_id, locator, quote}`).

Prior work fields: `paper_id`, `title`, `abstract`, `year`, `doi`, `venue`,
`claims[]`, `method`, `outcome`, `data`, `context`.

If `claims` are absent, sentences with proposal cues ("we propose", "we develop",
"we show", "this study") are extracted, capped at 8. If no cue sentence exists,
the first three abstract sentences are used.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | proposal, prior works, assessments, project verdict, counts, scope, missing |
| `novelty.md` | readable report with claim verdicts and comparison tables |
| `claims.csv` | one row per proposal claim: type, verdict, confidence, closest prior |
| `comparisons.csv` | one row per claim x prior: coverage, Jaccard, relation, shared terms, differences |
| `prior_work.csv` | the supplied prior corpus as normalised |
| `verdict.json` | project verdict + claim assessments + missing evidence |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Assess

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

### 2. Read the verdict in scope

Open `novelty.md` and `claims.csv`:

- the scope line names the corpus size;
- every claim has a type, verdict, closest prior and confidence;
- `unclear` is a real outcome, not a failure to be hidden;
- numeric performance claims without proposal evidence are `unclear`;
- `missing_evidence` lists what the proposal still needs.

Do not convert "novel relative to 7 supplied works" into "globally novel".

### 3. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator recomputes coverage relations, checks claim/prior coverage,
verifies that the closest prior is the max-coverage one, checks verdict
consistency and rejects a global-novelty claim.

### 4. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

## Method and rubric

### Claim decomposition

- Use supplied `claims`/`contributions`/`findings`.
- Otherwise pick sentences with proposal cues; fallback to the first sentences.
- Cap at 8 claims.
- Claim type: `performance` (numbers, improve/reduce/error/accuracy), `validation`
  (validate/evaluate/benchmark/trials), `method` (develop/propose/combine/hybrid/
  model), `application` (apply/deploy/scale).

### Term comparison

- Tokenise, drop stopwords and tokens < 3 chars, stem common suffixes.
- `coverage = |shared| / |claim terms|` — how much of the claim the prior covers.
- `jaccard = |shared| / |union|` — symmetric overlap.
- Shared terms are listed in `comparisons.csv`.

### Relation

| Condition | Relation |
|---|---|
| coverage >= 0.80, Jaccard >= 0.45, same method family | `identical` |
| coverage >= 0.55 or Jaccard >= 0.35 | `overlapping` |
| coverage >= 0.30 or Jaccard >= 0.15 | `related` |
| otherwise | `distinct` |

Method families are detected from explicit cues: random forest, process-based,
hybrid, deep learning, meta-analysis, field trial, remote sensing.

### Claim verdict

| Situation | Verdict |
|---|---|
| performance claim, no proposal evidence/evaluation plan | `unclear` |
| performance claim with evidence but prior reports same benchmark | `unclear` (abstract-level) |
| closest relation `identical` | `not_novel` |
| closest relation `overlapping` | `incremental` |
| closest relation `related`/`distinct`, claim has >= 5 terms | `novel` |
| claim has < 4 terms, or no prior corpus | `unclear` |

`incremental` means the claim overlaps an existing line but adds or changes a
method, data or context element. The `differences` column names what was detected.

### Project verdict

- all claims `not_novel` → `not_novel`;
- all claims `novel` → `novel`;
- all `unclear` → `unclear`;
- otherwise → `incremental`.

Confidence is heuristic: base 0.6 for >= 5 prior works, 0.45 for fewer; capped at
0.55 if any claim is unclear and at 0.40 if fewer than 3 prior works. A `not_novel`
claim with an identical prior gets 0.80. Confidence is not a probability.

### Evidence support

- `proposal_evidence_present`: an `evidence` entry links to the claim.
- `asserted_without_evidence`: numeric/performance claim without evidence.
- `not_assessed`: no evidence supplied, non-performance claim.

Missing evidence is listed in `verdict.json.missing_evidence` and in the report.

## Failure handling

| Situation | Behaviour |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No title/abstract | `status: empty` |
| No claims | extract from abstract; if none, a documented fallback claim |
| No prior work | every claim `unclear`, `partial`, explicit uncertainty |
| Prior abstract missing | title-only comparison; missing note |
| Claim too short | `unclear`, confidence <= 0.35 |
| Numeric claim without evidence | `unclear`, support flag, missing note |
| Duplicate prior ids | both compared; validator coverage mismatch |
| Contract unknown key | null placeholder + `unmapped` |

## Limits

- Finite corpus; no live search; absence is not global novelty.
- Lexical overlap is a screening aid, not semantic entailment.
- Abstract-level comparison misses full-text overlap.
- No patent/legal novelty, no quality/feasibility/ethics assessment.
- English/Chinese stemming is shallow; other languages need case-specific terms.
- No network, credentials, or official score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json`: an invented hybrid soil-carbon proposal against 7
invented prior works.

| Claim | Type | Closest prior | Coverage | Verdict |
|---|---|---|---|---|
| C1 hybrid process + random forest | method | W3 hybrid ML | 69% | incremental |
| C2 validate across 12 trials | validation | W4 long-term trials | 63% | incremental |
| C3 25% error reduction | performance | W1 random forest | 63% | unclear (no evidence) |

Project verdict: `incremental`, confidence 0.55, scoped to 7 works. See
`examples/expected.md`.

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
