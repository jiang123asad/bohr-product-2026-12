---
name: deep-research-evidence-synthesis
description: Decompose a research question into sub-questions, map a finite evidence snapshot to each sub-question, separate quoted findings from explicitly labelled inference, report coverage, contradictions and corpus gaps, and attach a confidence with a stated basis to every claim. Use for deep-research reports, evidence syntheses, research briefs and gap analyses over a supplied paper set. Triggers include 深度研究, 证据综合, 子问题拆解, 证据表, 研究空白, 冲突证据, 置信度, deep research, evidence synthesis, sub-question decomposition, coverage matrix, research gaps.
---

# Deep research evidence synthesis

A transparent synthesis over a **finite snapshot**. It decomposes the question,
maps verified quotes to sub-questions, keeps findings and inference in separate
buckets, shows contradictions instead of averaging them, and marks a gap as a
corpus gap rather than a claim about the world. Every claim names its evidence
and its confidence basis. No citation is invented.

Evaluator entry points: `/skills/weekly-skill/scripts/run.py`, `/skills/weekly-skill/scripts/validate.py`, and `/skills/weekly-skill/scripts/selftest.py`.

## When to use

Use when the task supplies a research question plus a set of papers/evidence and
asks for:

- a structured deep-research answer rather than a flat summary;
- a sub-question decomposition with coverage per sub-question;
- an evidence table that links each conclusion to a quote and locator;
- explicit findings vs inferences vs gaps;
- contradiction reporting and confidence per claim;
- a defensible "what is missing from this snapshot" section.

Do not use for: live literature search, systematic-review screening counts,
full-text appraisal of study quality, or writing a publication-ready review.
Those are separate tasks; this Skill uses the snapshot it is given.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | `research_question`, `papers[]`/`evidence[]`, optional `sub_questions[]`, optional `output_contract` |
| `/input/task.md` | no | instructions |
| files under `/input/**` | optional | paper full text/abstract; a paper `path` is read if present |

Paper fields: `paper_id`, `title`, `authors`, `year`, `doi`, `venue`, `design`,
`abstract`/`text`, `path`, `findings[]`. A finding is
`{quote, locator?, sub_question_id?, direction?, outcome?, kind?, value?}`.

`direction` is one of `increase`, `decrease`, `no_effect`, `mixed`, `unclear`; if
omitted it is inferred from the quote's cues. `kind` is `finding` or `inference`.
A quote that is not verbatim in the supplied text is marked `verified: false` and
excluded from claims.

## Outputs

| File | Purpose |
|---|---|
| `result.json` | question, sub-questions, papers, evidence items, claims, coverage, contradictions, gaps, counts, uncertainty, contract echo |
| `synthesis.md` | readable report: decomposition, coverage, claims, contradictions, limits |
| `evidence.csv` | every evidence item with paper, quote, locator, direction, mapping |
| `claims.csv` | claim id, type, text, papers, evidence, confidence, basis |
| `coverage.csv` | per-sub-question papers/evidence/status |
| `decomposition.json` | the sub-question list and its source (`case` or `template`) |

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Prepare the synthesis

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage prepare
```

Reads papers, verifies quotes against the supplied text, builds the coverage
matrix, claims, contradictions and gaps. A complete result exists after this
command.

### 2. Review coverage and claims

Read `/app/output/synthesis.md`:

- `coverage.csv` shows `covered` / `partial` / `gap` per sub-question;
- `claims.csv` distinguishes `finding`, `inference`, `gap`, `contradiction`;
- every claim has `confidence_basis`;
- `contradictions` are unresolved and name both papers.

Optionally replace claims for a sub-question with agent-written claims in
`/app/work/synthesis.json`:

```json
{"claims": [
  {"claim_id": "AC001", "sub_question_id": "SQ1", "type": "inference",
   "text": "...", "evidence_ids": ["EV001", "EV002"],
   "confidence": 0.7, "confidence_basis": ["two field reports"]}
]}
```

Only existing `evidence_ids` are accepted. A claim citing an unknown id is
rejected; baseline claims for that sub-question remain.

### 3. Finalize

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --stage finalize --claims /app/work/synthesis.json
```

### 4. Validate

```bash
python /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
```

The validator re-reads every paper, re-segments it, checks every verified quote
and locator, checks claim→evidence links, confidence ranges, coverage counts,
contradiction directions, DOI provenance and the contract echo.

### 5. Self-test

```bash
python /skills/weekly-skill/scripts/selftest.py
```

## Method and rubric

### Decomposition

If `sub_questions` is supplied, use it and preserve ids/dependencies. Otherwise
generate five template sub-questions: reported effect, populations/contexts,
methods/designs, agreement/contradiction, unresolved issues. Template questions
are labelled `source: template`; they are a decomposition aid, not evidence.

### Evidence extraction

1. If a paper supplies `findings[]`, each entry is a candidate evidence item.
2. Otherwise, collect result-like sentences from the abstract/results/findings
   sections (cues: `p <`, `%`, increase/decrease, no significant, associated,
   higher/lower, effect, Chinese equivalents).
3. Locate the quote in the paper's real blocks. If no exact block contains it,
   the item is `verified: false`, gets a reason, and is excluded from claims.
4. Direction is explicit or classified by cue order: null cues first
   (`no significant`, `no effect`, `no change`, `did not`, `无显著`), then mixed,
   then increase, then decrease, else unclear.
5. De-duplicate by locator within a paper.

### Mapping

- Explicit `sub_question_id` wins if it exists.
- Otherwise lexical coverage of the sub-question terms in the quote + paper title;
  best match is accepted at >= 0.16, else `unmapped`.
- Unmapped evidence is reported and does not create a claim. It still appears in
  `evidence.csv`.

### Claim types

| Type | Meaning | Must cite evidence? |
|---|---|---|
| `finding` | a result explicitly reported by one paper, quoted | yes |
| `inference` | a cross-study statement derived from the evidence (direction counts, consistency) | yes |
| `gap` | no verified evidence for a sub-question in this snapshot | no |
| `contradiction` | two verified findings with opposite directions on the same outcome | yes |

A finding's text is `"<paper title> reports: <verbatim quote>"`. An inference is
explicitly a statement about the snapshot, not about the field. A gap says "the
supplied snapshot contains no verified evidence", never "no one has studied this".

### Contradictions

Two evidence items conflict when they are from different papers, map to the same
sub-question, have the same outcome (when both declare one), and their directions
are `increase` vs `decrease`, `increase` vs `no_effect`, or `decrease` vs
`no_effect`. Term overlap is reported but is not used to suppress a conflict.
The resolution is `unresolved`; no paper is preferred by recency, venue or
citation count.

### Coverage

| Status | Rule |
|---|---|
| `covered` | >= 2 distinct papers with verified evidence |
| `partial` | exactly 1 paper |
| `gap` | 0 verified evidence items |

Coverage counts papers, not quotes, so one paper with three quotes cannot make a
sub-question look well covered.

### Confidence

Every claim has `confidence` in [0,1] and a non-empty `confidence_basis` list.

- Finding: `0.35 + 0.10 × min(n_evidence_for_SQ, 4) + 0.10` if the design is a
  systematic review, meta-analysis or RCT; capped at 0.90.
- Inference: `0.30 + 0.06 × min(n_evidence, 6) + 0.10` if all mapped directions
  agree; capped at 0.85.
- Gap: 0.20.
- Contradiction: 0.85 (the existence of the disagreement is well evidenced).

Confidence is an evidence-weight heuristic. It is not a probability that the
claim is true, and it does not transfer outside the snapshot.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing/invalid | `status: error`, exit 2 |
| No question and no papers | `status: empty` |
| Question but no papers | all sub-questions are gaps; `partial`; no fabricated evidence |
| Quote not found verbatim | `verified: false`, excluded from claims, listed in uncertainty |
| Paper path missing | metadata-only paper; no locator claims |
| Paper has no findings and no result-like sentence | no evidence from that paper; coverage reflects it |
| Sub-question unmapped | evidence listed as `unmapped`; no claim invented |
| One paper only | coverage `partial`, not `covered` |
| Conflicting results | `contradiction` claim, unresolved |
| Agent claim cites unknown evidence | rejected; baseline kept |
| Agent claim has no evidence | rejected |
| Contract unknown key | null placeholder + `unmapped` |

## Limits

- Finite snapshot; no live search and no claim of field-wide recall.
- Question decomposition is template-based when not supplied; it may miss a
  domain-specific sub-question.
- Extraction is sentence-level and lexical; it cannot read tables or figures.
- Study-quality appraisal is shallow (design label only); risk of bias is a
  separate review task.
- Gap means "not in this snapshot", not "absent from the literature".
- No network, credentials, or official score.

## Minimal example (synthetic — not a formal case answer)

`examples/mini_case.json` has 6 invented papers on biochar and soil organic
carbon, with 5 sub-questions. Expected:

- 9 verified evidence items, 0 unverified;
- SQ1 covered (P1, P2, P3, P4, P6), SQ2 partial (P4), SQ3 partial (P5),
  SQ4 gap (no long-term evidence), SQ5 partial (P5 inference);
- 3 contradictions on the SOC outcome (P3 no-effect vs P1/P2/P4 increases);
- claims include findings, inferences, one gap and contradiction claims, each
  with a confidence basis.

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
examples/fixtures/papers/
examples/expected.md
```

Version 1.0.0. Python 3.10+; standard library only.
