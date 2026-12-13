---
name: literature-screening-ranking
description: Screen and rank a finite set of candidate papers against a research question, with keep/maybe/exclude labels, direct/indirect/irrelevant relevance, duplicate and preprint-version merging, per-record evidence quotes, confidence, and a deterministic audit trail. Use for literature screening, relevance ranking, triage, deduplication, conflict handling, or a reviewable shortlist, including 文献筛选, 智能排序, 相关性判断, 去重, 预印本与正式版本.
---

# Literature screening and intelligent ranking

A Skill for turning a finite candidate list into a reviewable shortlist. It does
not search live databases, read full texts, or write a review. It judges the
records it is given, keeps every original record traceable, and states what it
could not determine.

## When to use

Use when the input contains:

- a research question and/or inclusion-exclusion criteria, and
- a finite list of candidate papers with at least a title, usually an abstract.

Typical requests: "screen these 200 records", "which of these are core evidence",
"put the key papers first", "merge the preprint and the published version",
"explain why each paper was excluded", "give me a defensible top-10".

Do not use for: live database retrieval, full-text eligibility, meta-analysis,
or writing the review. Those are separate tasks.

## Inputs

| Path | Required | Content |
|---|---|---|
| `/input/case.json` | yes | case id, research question, criteria, candidate records, optional `output_contract`, optional query log and annotations |
| `/input/task.md` | no | task-specific instructions; read it if present |

The candidate schema varies. The script adapts to common field names
(`candidates`, `papers`, `records`, `items`, `results`, nested `queries`, dict
keyed by paper id) and common field aliases (`title`/`paper_title`,
`abstract`/`summary`, `year`/`publication_year`, `doi`/`DOI`,
`venue`/`journal`, `authors`/`creator`, etc.). It never invents a missing field.

## Outputs

All outputs go under `/app/output`:

| File | Purpose |
|---|---|
| `result.json` | the machine-readable result, including `case_id`, `status`, `output_contract`, all ranked candidates, counts, duplicates, conflicts, missing fields, evidence log, uncertainty, sources and change records |
| `review.csv` | one row per candidate for human review: rank, label, score, reason, evidence, duplicate link |
| `review.md` | readable review table plus duplicate groups and limitations |
| `worklist.md` | candidate cards and the decision rubric used by the agent |
| `judgment_template.json` | per-candidate judgment template, prefilled with the heuristic baseline |
| `validation.json` | independent validation report (written by `validate.py`) |

The agent's working judgment file is `/app/work/judgments.json`. It is not a
formal output and must not contain prepared answers.

## Workflow

Run with the installed path. The evaluator installs this package as
`/skills/weekly-skill`; if it is installed elsewhere, substitute that path.

```bash
SKILL_DIR=/skills/weekly-skill
```

### 1. Prepare a baseline and the worklist

```bash
python "$SKILL_DIR/scripts/screen.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --stage prepare
```

This always writes a complete `result.json` using the deterministic heuristic,
so a usable deliverable exists even if the agent runs out of time. It also writes
`worklist.md` and `judgment_template.json`. **Prepare never reads an existing
judgments file**, including the default `/app/work/judgments.json`; stale work
cannot leak into a fresh baseline.

### 2. Judge every candidate

Read `/app/output/worklist.md`. For each candidate, check the title **and**
abstract against the question and criteria, then edit
`judgment_template.json` and save it as `/app/work/judgments.json`.
Keep the top-level `case_id` unchanged and equal to the case. Replace the
`PREFILLED BY HEURISTIC` note after reviewing each row, even when you agree with
its label. The template carries a heuristic fingerprint: an entirely untouched
row is treated as heuristic-only, never as an agent judgment, and the result
stays `partial`.

Rules for the agent:

1. Do not promote a paper because a query keyword appears in the title.
2. Identify the object, population/species, method/design, outcome and time
   range. Mark each as `match`, `partial`, `mismatch` or `unknown`.
3. Quote a verbatim sentence from the title or abstract in
   `evidence[0].quote`. Do not paraphrase inside the quote field.
4. Use `keep` only for direct evidence that answers the question **and has
   confidence >= 0.60**. Use `maybe`
   for method references, background reviews, incomplete records, lower-confidence
   direct judgments, or conflicts. Use `exclude` for out-of-scope, non-research,
   retracted, explicit-exclusion matches, or duplicate records.
5. If the abstract is missing, judge from the title and mark
   `insufficient_info`; do not guess the result. If the title is missing, leave
   it missing—never replace it with an abstract prefix.
6. If two labels conflict in the input annotations, mark `conflict` and explain
   which evidence resolves it; if unresolved, leave `maybe`.
7. If there are more than 40 candidates, judge all records whose
   `needs_review` is true in `worklist.json`, and accept the heuristic label for
   the remaining clear cases. Record this in `notes`.
8. If time is short, save the judgments you have and run finalize. A partial
   result with honest limits is better than an unfinished one.

Judgment schema (one object per candidate):

```json
{
  "id": "p1",
  "relevance": "direct",
  "label": "keep",
  "sublabel": "core_evidence",
  "confidence": 0.86,
  "facets": {
    "object": "match",
    "population": "match",
    "method": "match",
    "outcome": "match",
    "time": "match"
  },
  "reason_codes": ["R0"],
  "evidence": [
    {"field": "abstract", "quote": "verbatim sentence from the abstract"}
  ],
  "notes": "why this decision, including any residual doubt"
}
```

Allowed values:

- `label`: `keep` | `maybe` | `exclude`
- `relevance`: `direct` | `indirect` | `irrelevant`
- `sublabel`: `core_evidence` | `method_reference` | `background` |
  `duplicate_version` | `out_of_scope` | `insufficient_info` | `conflict` |
  `non_research`

### 3. Merge judgments, rank, and write the final result

```bash
python "$SKILL_DIR/scripts/screen.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --judgments /app/work/judgments.json \
  --stage finalize
```

This merges the agent judgments with the deterministic bookkeeping, transfers a
version-group judgment to the canonical record when needed (each transferred
evidence item gets the donor's `source_id`), forces duplicate members to
`exclude/duplicate_version`, ranks, and rewrites `result.json`, `review.csv` and
`review.md`. Object-form judgments with a missing/mismatched `case_id`, malformed
JSON, and untouched heuristic templates are not promoted to agent/ok; they are
reported under `judgment_input` and `uncertainty`, with heuristic fallback as
needed. Legacy bare judgment lists remain readable but produce `partial` because
their case id cannot be verified.

### 4. Validate independently

```bash
python "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Exit code 0 means no structural errors. Warnings about evidence quotes mean the
quote was paraphrased or not found verbatim; fix the quote and rerun. Do not
silence a warning by deleting the evidence.

### 5. Self-test (optional but recommended before submission)

```bash
python -B "$SKILL_DIR/scripts/selftest.py"
python -B "$SKILL_DIR/scripts/regression_test.py"
```

The self-test uses `examples/mini_case.json` and `examples/mini_judgments.json`,
both **synthetic**. It checks the expected labels, the duplicate merge, the rank
order, and the validator. The focused regression suite covers stale and damaged
judgment inputs, untouched templates, explicit exclusions, the confidence gate,
review-aware method scoring, version conflicts and evidence provenance, stable
tie groups, and missing titles.

## Decision rubric

### Relevance tiers

| Tier | Meaning | Typical evidence |
|---|---|---|
| `direct` | The paper studies the same object and population, uses a design that can answer the question, and reports the relevant outcome within the time range. | A trial, cohort, experiment or requested synthesis in the target setting. |
| `indirect` | One core facet differs or is only partially covered: adjacent population, method reference, background review, or a different but related outcome. | A review, a different design, an animal study for a human question, an older study. |
| `irrelevant` | The object is different, the record is out of scope, retracted/non-research, or it is a duplicate version of another record. | Title keyword only; wrong disease; editorial; erratum; duplicate. |

### Labels

| Label | Decision condition | Boundary handling |
|---|---|---|
| `keep` | `direct` and confidence >= 0.60; primary evidence, or a synthesis when the question asks for one. | A direct paper with a missing abstract becomes `maybe/insufficient_info` until verified. |
| `maybe` | `indirect`; or `direct` with confidence < 0.60; or missing abstract, conflicting annotations, unresolved version, or a borderline time/population match. | This is the human-review queue, not a silent discard. |
| `exclude` | `irrelevant`; out of scope; retracted/editorial/erratum; or a duplicate version. | A duplicate row keeps its own id and points to the canonical record; the work itself is not lost. |

Do not use `keep` for a review merely because it mentions every keyword. A review
is `keep` only when the question asks for a synthesis; otherwise it is
`maybe/background`.

### Reason codes

| Code | Meaning |
|---|---|
| `R0` | Direct match on object, method and question |
| `R1` | Object/topic mismatch |
| `R2` | Population/species mismatch |
| `R3` | Design/method mismatch with the eligibility criteria |
| `R4` | Outside the stated time range |
| `R5` | Review/background rather than primary evidence |
| `R6` | Insufficient abstract or metadata |
| `R7` | Duplicate/version of another record |
| `R8` | Retracted, editorial, erratum or other non-research record |
| `R9` | Conflicting annotations; escalated |
| `R10` | Matches an explicit exclusion criterion |
| `R11` | Weak relevance |

Every record carries at least one code, a reason sentence, an evidence quote (or
an explicit `insufficient_info` note) and a confidence value.

## Ranking and ties

The primary key is the label group: `keep` before `maybe` before `exclude`. This
prevents a high lexical score from pushing an irrelevant paper above a retained
one. Inside a group, the score is:

$$
100 \times (0.50\,rel + 0.15\,design + 0.15\,method + 0.08\,recency + 0.07\,evidence + 0.05\,metadata)
$$

- `rel`: 1.0 direct, 0.55 indirect, 0.0 irrelevant.
- `design`: 1.0 RCT, 0.85 cohort/observational, 0.88 primary article, 0.68
  systematic review (0.90 when a synthesis is requested), 0.48 narrative review,
  0.55 conference abstract, 0.40 protocol, 0.15 editorial.
- `method`: 1.0 match, 0.55 partial, 0.10 mismatch, 0.50 unknown. For a review,
  the score is capped at 0.60 only when a synthesis was **not** requested; a
  review request is passed into this component.
- `recency`: 1.0 inside the stated range (or last 5 years), 0.8 within 10 years,
  0.6 within 20 years, 0.4 older, 0.2 outside the stated range, 0.5 unknown.
- `evidence`: 1.0 quantitative result in the abstract, 0.75 qualitative abstract,
  0.55 short abstract, 0.25 title only.
- `metadata`: fraction of title, abstract, year, DOI, venue and authors present.

Tie-break, in order: label group, score descending, year descending, normalized
title ascending, id ascending. This is deterministic across reruns. Every
`(label, score)` tie receives one stable `tie_group` (`T01`, `T02`, ...), even if
exclusion-sublabel sorting makes its members non-adjacent; the output never hides
a large tie behind an arbitrary order.

`review_k` is 10 by default (or the number of records if smaller). It is a triage
window, not a gold-standard metric. `precision_at_k` and `ndcg_at_k` are `null`
when the case has no gold labels; the Skill does not invent them.

## Duplicates, versions and conflicts

- **Same DOI / arXiv id / PMID**: one work. The canonical record is the published
  version (not a preprint), then the most complete record, then the newest.
- **Near-identical title + first author + year (within 2 years)**: one work. A
  title that is a prefix of another (e.g. a Chinese title plus "预印本") is merged
  when the shorter title is at least 10 characters (18 for English). Title
  evidence does **not** merge ordinary records with different DOIs or clearly
  conflicting years. An explicit preprint/published pair may have different
  repository/journal DOIs and still merge on this title/author/year evidence
  (the existing mini case requires this cross-version exception).
- **Formal publications with arXiv ids**: an arXiv id alone does not make a
  journal article a preprint. Explicit preprint type/venue/DOI still does.
- **Duplicate rows are not deleted**: each keeps its id, `duplicate_of` and
  `version_role`, and is labeled `exclude/duplicate_version`. Counts distinguish
  input records from unique works. When a canonical row inherits a judgment,
  transferred evidence carries the donor record's `source_id`; do not attribute
  a preprint-only quote to the published record without that provenance.
- **Same study, multiple reports**: merge only on an identifier or a near-identical
  title/author/year. Otherwise keep both and note the relationship; do not merge
  two different studies that share a topic.
- **Conflicting annotations**: record the conflict, set `maybe/conflict` unless
  the agent resolves it with evidence, and list the labels in `conflicts`.
- **Missing title**: leave `title` empty and list the id in
  `missing.missing_title_ids`; never substitute the abstract's first 120
  characters.
- **Missing abstract**: `maybe/insufficient_info` with confidence <= 0.45 unless
  the title is clearly out of scope.
- **Missing year**: time facet `unknown`; do not exclude solely for a missing year.
- **Retracted / editorial / erratum**: `exclude/non_research` with `R8`.
- **Empty candidate set**: `status: "empty"`, empty lists, no fabricated records.
- **Unreadable input**: `status: "error"`, an honest error message, no fabricated
  records.
- **Output contract conflict**: preserve `output_contract` verbatim; fill the keys
  that map to known result fields; list unmapped keys in `contract_compliance`.

## Output contract

`result.json` always contains:

```json
{
  "case_id": "...",
  "status": "ok | partial | empty | error",
  "research_question": "...",
  "screening_scope": {},
  "counts": {},
  "judgment_input": {},
  "metrics": {},
  "candidates": [],
  "ranked_candidates": [],
  "screening": [],
  "kept": [],
  "maybe": [],
  "excluded": [],
  "duplicates": [],
  "conflicts": [],
  "missing": {},
  "evidence_log": [],
  "uncertainty": [],
  "notes": "...",
  "sources": [],
  "change_records": [],
  "output_contract": {},
  "contract_compliance": {},
  "validation": {}
}
```

`candidates` contains every input record exactly once. `kept`, `maybe` and
`excluded` are id lists. `duplicates` contains one group per unique work, with
`canonical_id`, `member_ids` and the merge reason. `sources` records the input
file and hash; this Skill does not claim a live database search.

## Failure handling

| Situation | Action |
|---|---|
| `case.json` missing or unreadable | Write `status: "error"` with the path and reason; do not invent records. |
| Candidate list empty | Write `status: "empty"`; explain that no relevance judgment is possible. |
| Some records lack title/abstract/year/DOI | Screen what is present; list the missing fields and lower confidence; never backfill from memory. |
| Judgments file missing or malformed | Fall back to the heuristic, mark `judged_by: heuristic`, `status: "partial"`, and name the unjudged ids and read error. |
| Judgments `case_id` missing/mismatched | Reject object-form judgments, use heuristic fallback, and disclose the rejection in `judgment_input`; legacy bare lists remain partial because they are unverified. |
| Unmodified heuristic template | Do not count it as agent work; retain heuristic labels and `partial` status. |
| Duplicate ids in the input | Keep both rows with `#1`, `#2` suffixes; report the original id in `input_id`. |
| Output contract names unknown fields | Echo the contract, fill recognized keys, set unknown keys to `null`, and report them as unmapped. |
| Validation fails | Fix the structural issue and rerun; do not delete failing rows or suppress the report. |

## Limits

- This is screening of a **finite snapshot**, not a live systematic search. It
  makes no claim of global recall.
- It judges titles and abstracts, not full texts. A `keep` is a triage decision,
  not a final eligibility decision.
- Confidence is a calibrated judgment aid, not a probability that the paper is
  correct.
- The heuristic baseline is deliberately conservative; the agent's per-record
  judgment is what resolves semantic cases such as "review vs primary",
  "animal vs human", and "keyword in title but wrong object".
- No external API, database, credential or network access is required.

## Minimal example (synthetic, not a formal case result)

```bash
python "$SKILL_DIR/scripts/screen.py" \
  --input "$SKILL_DIR/examples/mini_case.json" \
  --task "$SKILL_DIR/examples/none.md" \
  --out /tmp/mini_out \
  --judgments "$SKILL_DIR/examples/mini_judgments.json"
```

Expected shape: `p1` (randomized trial) ranked 1 `keep/core_evidence`; `p2`
(preprint of `p1`) merged and ranked last `exclude/duplicate_version`; `p3`
(systematic review) `maybe/background`; `p4` (rat study) and `p5` (cancer
genomics) `exclude/out_of_scope`. See `examples/expected_mini_result.md`. The
records and judgments are synthetic and exist only to exercise the pipeline.

## Files

```
SKILL.md
scripts/screen.py          deterministic screening, dedup, ranking, output
scripts/validate.py        independent structural and provenance checks
scripts/selftest.py        synthetic end-to-end mini-case test
scripts/regression_test.py focused review-defect regressions
assets/synonyms.json       bilingual synonym table for the heuristic only
references/labeling-guide.md
references/scoring.md
references/conflict-rules.md
references/output-contract.md
references/schema-map.md
examples/mini_case.json
examples/mini_judgments.json
examples/expected_mini_result.md
```

Version 1.0.0. Python 3.10+; standard library only. No network, no credentials.

