---
name: defensive-free-discussion-drafter
description: >-
  Draft a discussion section from research records and an outline while separating reported findings, necessary limitations, unverified questions and future recommendations, and lint every candidate sentence before it enters the draft. Use when a case supplies results, notes and an outline and asks for a complete discussion draft that keeps claims clear and boundaries evidence-based. Triggers include discussion drafting, 讨论初稿, 讨论起草, 防止冗余防御性表达, avoid defensive language, limitations paragraph.
---

# Discussion drafting without redundant defensiveness

A Skill for writing the discussion from the evidence outward. It decides what kind of statement each record supports before composing prose, so an unresolved question never becomes a study defect and a vague caveat never dilutes a reported finding.

## When to use

- The case supplies research records, findings, limitations, future recommendations and a discussion outline.
- The requested deliverable is a complete, editable discussion body within a word range and style.
- The author needs the distinction between reported facts, unverified questions and future work to be visible in the prose.

Do not use when:

- The manuscript already exists and only needs redundant caveats removed; use the defensive-language editor.
- The task is to judge whether a request triggers editing; use the router package.
- The task is terminology, LaTeX or AI-feature editing.

## Inputs

| Path | Content |
|---|---|
| `/input/case.json` | research records, discussion outline, word range, style, audience, optional output_contract |
| `/input/task.md` | section and word-range requirements, author preferences |
| `/input/materials/` | optional notes, tables or docx files with research records; records may be a JSON list or prose |

The schema varies. The script reads common aliases and nested keys, and never
invents a missing field. If `/input/task.md` conflicts with `case.json`, the
task file wins for scope and the case wins for facts; the conflict is recorded.

## Outputs

| File | Purpose |
|---|---|
| `discussion.md` | clean editable discussion body, no source markers or self-assessment table |
| `discussion_annotated.md` | the same draft with invisible `<!-- src:... -->` markers for audit |
| `claim_map.json` | sentence to record mapping with locator and status |
| `lint_report.csv` | defensive spans caught before entry, with action and reason |
| `checklist.md / checklist.json` | D1-D8 drafting checks and pass/fail details |
| `result.json` | contract-preserving result with status, counts, evidence map, uncertainty, missing and optional `edit_gate` |

All paths are under `/app/output`. `result.json` always contains `case_id`,
`challenge_id`, `status`, `output_contract`, `summary`, `artifacts`, `evidence`,
`uncertainty`, `missing`, `sources`, `change_records` and `validation`.

## Workflow

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work

python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json

python -B "$SKILL_DIR/scripts/selftest.py"
```

`run.py` writes a complete baseline before any optional agent pass. If time is
short, the baseline is still a usable deliverable. `validate.py` exits 1 on a
structural error and prints a JSON report. `selftest.py` uses only the synthetic
example in `examples/`.

## Method / rubric

1. Collect records from `materials`, `research_records`, `records`, `findings`, `observations` or readable documents. Split them into sentence units with a parent record id and locator.
2. Normalize each unit's status: `reported`, `limitation`, `future`, `unverified` or inferred from explicit cues. A status declared in the input wins over a cue.
3. Assign each unit a role: finding, interpretation, background, limitation, future, conclusion or unverified. Numbers and result verbs make a finding; `suggest`/`indicate` makes an interpretation; a design boundary makes a limitation.
4. Run the named defensive rules on each candidate sentence *before* composition. Canonicalize English/Chinese surface rules to the same decision, remove empty framing and double hedges, suppress unsupported alternatives, and clean dangling clauses. A declared limitation/future record is direct evidence for its own bounded proposition; other sentences cannot corroborate themselves. A generic future plea must name a research gap.
5. Suppress every `unverified` record and unverified outline item, and exclude both from the evidence pool. Record them in `suppressed` and `lint_report.csv`; never rewrite them as defects or use them to justify another caveat. Never auto-delete a number or citation: if cleanup would lose one, preserve the source sentence and mark `needs_review`.
6. Compose only non-empty sections in order: Principal findings, Interpretation, Comparison with prior work, Limitations, Future directions, Conclusion. An explicit `language: zh` (including the output contract) localizes the headings; facts and section order do not change.
7. Write the clean body with headings only; keep source markers in a separate annotated copy. Build both the claim map and `evidence`/`evidence_log` with direct quotes and locators, then run D1-D8. If `--edits` is supplied, admit it atomically only when its structure and every sentence pass the same pre-entry source gate; otherwise keep the safe baseline and return `partial` with rejected spans in `edit_gate`.

Thresholds and status rules:

| Rule | Value |
|---|---|
| D1 | every finding sentence has a record id and locator |
| D2 | every limitation is recorded in the materials |
| D3 | no unverified outline item appears as a defect |
| D4 | no empty framing or double hedge in the draft |
| D5 | no generic future-work boilerplate without a named gap |
| D6 | negative results and design boundaries are retained |
| D7 | every number in the draft occurs in the materials |
| D8 | word count is inside the requested range, or no range was requested |

## Failure handling

- No records and no outline: `status: empty`; do not write a generic discussion.
- An outline item is marked unverified: suppress it, exclude it from evidence, list it in `suppressed`, and do not turn it into a defect. Outline prose is never used as a factual substitute for a missing record.
- A record contains both a finding and a vague caveat: keep the finding, remove the caveat, and record the span in the lint report.
- A caveat contains a number: never delete the number; keep the sentence or rewrite it without losing the value.
- An agent-supplied `--edits` draft adds an unsourced sentence or changes the required sections: the entire candidate is blocked before entry, the complete safe baseline remains the clean deliverable, `edit_gate.status` is `rejected`, and the run is `partial` rather than presenting flagged prose as the result.

## Limits

- Does not invent transitions, interpretations or limitations that the records do not contain.
- The prose can be stitched from record sentences and may need author smoothing; the Skill prioritizes traceability over fluency.
- Does not search the literature or verify whether a stated limitation is complete.
- The linter is lexical; subtle hedges that use field-specific phrasing may be missed and are left in place.
- The optional agent gate is deliberately conservative: it accepts only the baseline section structure and exact source/approved-baseline sentence wording, not a new paraphrase. Rejected candidates remain available only as audit data, never as the clean body.

## Design references

The implementation uses the public architectures of [proselint](https://github.com/amperser/proselint) (named checks, precise spans, structured replacement/diagnostic records, selectable rules) and [write-good](https://github.com/btford/write-good) (narrow lint rules, index/offset suggestions, opt-out and whitelist-style exceptions). These are software-design references, not authorities for deciding whether scientific uncertainty is necessary. Evidence status and the explicit exceptions above always take precedence over a lexical match. No runtime dependency or network call is introduced.

## Minimal example

`examples/mini_case.json` is synthetic with seven records and four outline items. Two findings, one interpretation, one limitation and one future recommendation enter the draft; one unsourced alternative explanation and two unverified items are suppressed. The clean draft is 72 words against a 70-260 word range and all eight checklist items pass.

The example is labelled `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`. It is a
test fixture, not a prepared answer for any fixed case.
