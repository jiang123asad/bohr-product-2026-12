---
name: ai-feature-context-triage
description: >-
  Decide whether each script-flagged AI-like feature is a real editing problem in context, using must_fix, optional or preserve, with protected-function codes, reasons and a binary verdict, without rewriting the manuscript. Use when a case supplies candidate anchors and asks which ones need editing, whether a comparison or enumeration is functional, or how to protect definitions, method order, evidence limits and conclusion boundaries. Triggers include AI 特征判别, 是否构成编辑问题, must_fix, preserve, contextual triage.
---

# Contextual triage of AI-like features

A Skill for separating a formal pattern match from an editing problem. It never rewrites; it makes a contextual decision for every candidate and protects expressions that carry definition, method order, scope or evidence strength.

## When to use

- A script has already produced candidate anchors, and the task asks which candidates actually need editing.
- The editor needs `must_fix`, `optional` or `preserve` labels with reasons and protected elements.
- The manuscript contains definitions, method sequences, numeric qualifications, negation scope or conclusion boundaries that must not be flattened.

Do not use when:

- The task asks for a rewritten manuscript; use the faithful editor.
- No candidate list and no manuscript is supplied.
- The request is a legal/medical disclaimer, a verbatim quote or a reviewer-response letter.

## Inputs

| Path | Content |
|---|---|
| `/input/case.json` | manuscript, candidate anchors, author edit scope, locked requirements, terminology or design notes, optional output_contract |
| `/input/task.md` | decision criteria, protected sections and output expectations |
| `/input/materials/` | docx with candidate highlights, txt, md or json manuscript files |

The schema varies. The script reads common aliases and nested keys, and never
invents a missing field. If `/input/task.md` conflicts with `case.json`, the
task file wins for scope and the case wins for facts; the conflict is recorded.

## Outputs

| File | Purpose |
|---|---|
| `decision_table.csv` | one row per candidate: observed features, function, decision, protected elements, reason code and handling |
| `decision_table.md` | human-readable table with the decision rules |
| `decisions.json` | machine-readable decisions grouped by candidate |
| `result.json` | contract-preserving result with counts, uncertainty and evidence |

All paths are under `/app/output`. `result.json` always contains `case_id`,
`challenge_id`, `status`, `output_contract`, `summary`, `artifacts`, `evidence`,
`uncertainty`, `missing`, `sources`, `change_records` and `validation`.

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
python "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work

python "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json

python "$SKILL_DIR/scripts/selftest.py"
```

`run.py` writes a complete baseline before any optional agent pass. If time is
short, the baseline is still a usable deliverable. `validate.py` exits 1 on a
structural error and prints a JSON report. `selftest.py` uses only the synthetic
example in `examples/`.

## Method / rubric

1. Collect candidates from an explicit `candidates` list or auto-detect features when no list is supplied; record whether the list was explicit or generated.
2. Annotate the section and nearby context for each candidate: definition, method sequence, condition/scope, evidence limitation, conclusion boundary, negation, quotation, numeric qualification, contrast, inference, epistemic modality or ordinary connective.
3. Choose the primary function by priority: protected functions first (definition, method order, condition scope, evidence limitation, conclusion boundary, negation, quotation, numeric qualification), then contrastive connective, inference, modality, apposition, ordinary connective.
4. Apply type-specific decision rules. A formulaic transition before a real contrast is `preserve`; an empty triad that repeats two items is `must_fix`; an inflated claim is `must_fix` unless it is a quoted or definitional statement; a hedge is `preserve` when it marks genuine uncertainty and `must_fix` when it is a double hedge.
5. Emit a binary verdict: `revise` for must_fix, `author_choice` for optional, `keep` for preserve. Include a reason code and a concrete handling direction.
6. Merge multiple em-dash decisions for one candidate into a single row with an `occurrences` count.
7. Never edit the manuscript. The output is a decision record, not a replacement draft.

Thresholds and status rules:

| Rule | Value |
|---|---|
| Decision labels | must_fix | optional | preserve |
| Binary verdict | revise | author_choice | keep |
| Protected functions | definition, method_order, condition_scope, evidence_limitation, conclusion_boundary, negation_scope, quoted_text, numeric_qualification |
| Reason codes | M1 meaning, M2 clarity, M3 tone, M4 context, P1-P7 protected functions |
| Status partial | a candidate has no matched context, or an author decision is required |

## Failure handling

- No candidates and no manuscript: `status: empty`; do not manufacture candidates.
- Candidate text cannot be located: keep the candidate, set `locator` to the candidate id, and mark `context: unmatched`.
- A candidate has multiple functions: record the primary function and list the secondary ones; do not duplicate the row.
- A locked requirement conflicts with a must_fix decision: set `preserve` and record the conflict in `uncertainty`.
- No manuscript is supplied: decide from the candidate text alone and state that section context is unavailable.

## Limits

- The decision is a contextual heuristic, not a semantic proof.
- Does not rewrite, translate, or verify citations.
- Cannot see layout, colour or comments that are not represented in the extracted text.
- Not a substitute for an author's judgment on voice and disciplinary convention.

## Minimal example

`examples/mini_case.json` is synthetic with twelve candidates C01-C12. The expected counts are 7 must_fix, 1 optional and 4 preserve. The protected cases include a definition, a method-order enumeration, a negation scope, a condition and a contrastive connective; the optional case is a supported emphasis that the author may keep.

The example is labelled `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`. It is a
test fixture, not a prepared answer for any fixed case.
