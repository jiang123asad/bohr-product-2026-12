---
name: defensive-language-editor
description: >-
  Edit a finished manuscript to remove unsourced doubts, double hedges, repeated disclaimers and overgeneralized claims while retaining design limitations, negative results, genuine uncertainty and the author's follow-up suggestions. Use when a case supplies a manuscript plus research records and asks for a complete revised draft with a change rationale and per-span keep/remove decisions. Triggers include 去除冗余防御性表达, 删去多余退让, clean defensive language, reduce hedging, keep limitations, 改稿说明.
---

# Remove redundant defensive language, keep necessary limits

A Skill for the revision pass on a finished discussion. It treats every defensive span as a decision: keep it because it carries a real boundary, remove it because it carries no evidence, or rewrite it because the claim is broader than the data.

## When to use

- A complete manuscript and research records or evidence notes are supplied.
- The task asks to remove redundant defensive language, repeated disclaimers or overgeneralized claims, while keeping necessary limitations.
- The author needs a full revised draft plus an explanation of the main changes and their material basis.

Do not use when:

- The manuscript does not exist yet; use the discussion drafter.
- The request is only to judge whether a span needs editing; use the triage or routing Skill.
- The text is a legal/medical safety disclaimer, a verbatim quotation or a reviewer-response letter.

## Inputs

| Path | Content |
|---|---|
| `/input/case.json` | manuscript, research records/evidence, edit requirements, optional output_contract |
| `/input/task.md` | authorized range, locked text, tone and preservation rules |
| `/input/materials/` | optional evidence notes, limitation records, docx or txt manuscript files |

The schema varies. The script reads common aliases and nested keys, and never
invents a missing field. If `/input/task.md` conflicts with `case.json`, the
task file wins for scope and the case wins for facts; the conflict is recorded.

## Outputs

| File | Purpose |
|---|---|
| `revised.md` | complete revised manuscript |
| `original.md` | the input text for comparison |
| `diff.patch` | unified diff of the revision |
| `rationale.csv / rationale.json` | one row per defensive span: source offsets, proposed/final action, reason, replacement and evidence |
| `fidelity_report.json` | numbers, citations and necessary-limitation retention |
| `result.json` | contract-preserving result with counts and uncertainty |

All paths are under `/app/output`. `result.json` always contains `case_id`,
`challenge_id`, `status`, `output_contract`, `summary`, `text` (the complete
revision), `artifacts`, `evidence`, `uncertainty` and the identical
`uncertainties` array, `missing`, `sources`, `change_records` and `validation`.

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
python "$SKILL_DIR/scripts/regression.py"
```

`run.py` writes a complete baseline before any optional agent pass. If time is
short, the baseline is still a usable deliverable. With `--edits /path/revised.md`,
the candidate is accepted only when every changed source byte stays in scope,
outside locks and inside a sentence with an actionable defensive decision;
all proposed edits must be observable, and every necessary limitation must
survive. A no-op, truncation or unsafe candidate is rejected in favour of the
complete deterministic revision, with `status: partial` and an explicit reason.
For an accepted alternative rewrite, `replacement_scope: sentence` means the
rationale carries the complete final sentence rather than an unreliable
character-diff fragment. `validate.py` exits 1 on a structural or final-response
audit error and prints a JSON report. `selftest.py` uses only synthetic fixtures.

## Method / rubric

1. Locate the manuscript from `manuscript`, `draft`, `text`, a named manuscript file, or the longest prose document. Locate evidence records separately; do not let the manuscript support its own caveats.
2. Detect defensive spans: empty framing, double hedges, unsourced alternative explanations, generic caution, generic future work, vague qualifiers, resource disclaimers, overgeneralized claims and repeated limitations.
3. Classify each span against the evidence. A specific design limitation or negative result is `necessary`; an unsourced alternative explanation is `redundant`; an item the materials mark unverified is `unverified`; an ambiguous span is `needs_review`.
4. Keep every necessary limitation, including one that has no defensive phrase of its own. Add it to the rationale as `retained_limitation` so the author can see it was checked.
5. Patch only authorized source ranges and never alter locked text. If case/task scopes conflict, use the task scope and return `partial`. Standalone boilerplate is removed whole; mixed finding/boilerplate sentences require an explicit safe clause boundary so the finding survives. If no safe boundary exists, retain rather than leave a purpose fragment. Collapse double hedges to one modal. Never apply a generic `none`/`all` → `the tested` replacement: retain and flag a universal claim unless an explicit safe scope is available.
6. Run a per-sentence multiset fidelity guard: if an edit would remove any occurrence of a repeated or unique number/citation, block the edit and record why. Never trade a datum for smoother prose.
7. Check that every necessary limitation survives, numbers/citations retain their multiplicities, and all changed bytes lie inside the authorized range and outside locks. Audit the final response against absolute source offsets: a reported removal/rewrite must touch its target, and unrelated or retained/flagged sentences must not be silently changed. `text`, `manuscript`, `revised_manuscript` and `main_result` must all contain the same complete final response. `status: ok` requires fidelity, retention, scope/lock and final-response audits to pass.

Thresholds and status rules:

| Rule | Value |
|---|---|
| Keep | specific design limitation, negative result, genuine uncertainty, scope condition, reported constraint |
| Remove | empty framing, double hedge, unsourced alternative, generic caution, generic future work, repeated disclaimer |
| Rewrite | double hedge; a caveat with an explicit safe local rewrite |
| Fidelity guard | number/citation occurrence multisets before must be contained in after; otherwise block |
| Status partial | a flagged/needs_review span, an unverified removal, a blocked edit, a scope/lock conflict or a failed retention check |

## Failure handling

- No manuscript: `status: empty`; do not generate a paper.
- No evidence records: specific limitations still stay; generic caveats are removed; `uncertainty` says that external support was unavailable.
- A caveat contains a number or citation: block the deletion and keep the sentence; list the block in `rationale.csv`.
- A repeated limitation appears twice: keep the first, remove the later duplicate, and record both locators.
- A span is ambiguous: keep it and mark `flag`; do not guess that it is redundant.
- `--edits` is unchanged, incomplete, outside defensive targets, or loses a necessary limitation: reject it, retain the complete deterministic revision, and explain the rejection instead of reporting baseline removals as agent-applied edits.
- A task lock bullet contains instruction prose around inline code: lock only the exact code span, not the instructional bullet.

## Limits

- Does not verify whether a limitation is scientifically complete; it checks whether the manuscript's claim is supported by the supplied records.
- Lexical detection can miss implicit hedging and field-specific cautious phrasing.
- Does not rewrite the scientific argument or add new limitations.
- A blocked edit leaves a redundant span in place; this is intentional when removing it would lose a number or citation.

## Minimal example

`examples/mini_case.json` is synthetic with eight sentences. The editor removes an empty framing phrase, an unsourced alternative explanation, a repeated limitation, a generic caution and generic future work; it collapses `may potentially` to `may` and retains the single-feed limitation. Seven rationale rows are produced: five removals, one rewrite and one keep.

The example is labelled `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`. It is a
test fixture, not a prepared answer for any fixed case.
