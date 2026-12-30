---
name: ai-feature-faithful-editor
description: >-
  Detect AI-like features in a manuscript as character spans, apply minimal meaning-preserving rewrites, and record a before/after feature ledger with fidelity checks for numbers, citations, negation and meaningful hedges. Use when an editor has already marked passages and asks to remove formulaic transitions, inflated claims, empty triads, not-X-but-Y frames, generic summaries, excessive hedging or em-dash overuse. Triggers include AI 味改写, 去 AI 味, 润色指定段落, faithful rewrite, feature ledger.
---

# Faithful editing of AI-like academic prose

A Skill for rewriting only the passages the editor marked. It treats a feature hit as a candidate, not a verdict; every change has a span, a rule, a rationale and a meaning-risk flag.

## When to use

- A manuscript plus numbered or highlighted targets is supplied, and the task is to produce a replacement draft.
- The editor names the features to remove: formulaic transitions, inflated claims, empty triads, not-X-but-Y, generic summaries, excessive hedging or em-dash overuse.
- The author needs a before/after diff and a feature ledger for review.

Do not use when:

- The task only asks whether a feature is a problem; use the triage package instead.
- The task is to draft a new section from materials, or to translate faithfully.
- The target is a legal, medical or safety disclaimer, a verbatim quotation or a reviewer-response letter.

## Inputs

| Path | Content |
|---|---|
| `/input/case.json` | manuscript, numbered targets or highlighted spans, edit requirements, optional output_contract |
| `/input/task.md` | target range, tone, section and preservation rules |
| `/input/materials/` | docx with yellow highlights, txt, md or json manuscript files |

The schema varies. The script reads common aliases and nested keys, and never
invents a missing field. If `/input/task.md` conflicts with `case.json`, the
task file wins for scope and the case wins for facts; the conflict is recorded.

Target discovery order: explicit `targets`/`candidates` in `case.json` →
numbered paragraphs in a Word manuscript (`E01 ...` at the start of a
paragraph) → paragraphs containing yellow-highlighted runs → paragraphs with a
detected feature. For a numbered Word paragraph the label prefix (`E01`) stays
outside the edited text and is preserved when the manuscript is rebuilt; the
whole paragraph after the label is one replaceable target and the highlighted
runs inside it locate the AI-style expressions. Paragraphs without a target
number or highlight are read-only context and are copied verbatim.

Optional settings may appear in `case.json` under `config`/`settings`/
`options` (or top level): `language`, `genre`, `tone`, `scope`,
`locked_targets` (ids or paragraph ids that must stay verbatim) and
`author_requirements`. They are echoed in `result.json.config_used`;
`result.json.scope_check.locked_scope_ok` confirms that only target paragraphs
changed and `targets[].locked` marks locked targets.

## Outputs

| File | Purpose |
|---|---|
| `edited_manuscript.md` | the replacement draft |
| `before_manuscript.md` | the original text for diffing |
| `feature_ledger.csv / feature_ledger.json` | one row per candidate: span, feature, action, before, after, rationale, meaning risk |
| `edit_diff.patch` | unified diff |
| `fidelity_report.json` | numbers, citations, negation and hedge checks |
| `result.json` | contract-preserving result |

All paths are under `/app/output`. `result.json` always contains `case_id`,
`challenge_id`, `status`, `output_contract`, `summary`, `artifacts`, `evidence`,
`uncertainty`, `missing`, `sources`, `change_records`, `validation`,
`config_used` and `scope_check`.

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

After the baseline run, read `feature_ledger.json` and the target paragraphs
and write a drop-in replacement for each target paragraph that needs a fuller
rewrite (reorder information inside the sentence, compress repetition, turn
abstract claims into concrete propositions, split long sentences) into
`/app/work/edits.json`, then run `run.py` again:

```json
{"targets": {"E01": "complete replacement text of the target paragraph"},
 "features": {"F0004": {"action": "keep", "note": "author keeps this triad"}}}
```

A `targets` override replaces the whole target paragraph text and wins over
per-feature overrides for that target; a `features` override is `keep`
(restore the original span), `rewrite` (`after` gives the new text) or
`delete` (`after` empty). Every override is still checked by
`fidelity_report.json`. Keep all numbers, units, citations, quoted strings,
terms, negation, necessary hedges, conditions, exceptions and the original
claim strength and research status (plan/example vs. observed result); when a
rewrite would change any of them, keep the original wording, mark `keep` or
`flag` in the ledger and state the reason in `uncertainty`/`missing` instead
of inventing content. If a target paragraph is already clear (for example it
only states the route and that work has not started), leave it unchanged and
say why in `uncertainty`.

## Method / rubric

1. Collect targets from an explicit `targets`/`candidates` list, from numbered `E01 ...` paragraphs or docx highlighted paragraphs, or from the paragraphs named in the task. If no targets are supplied, process the whole manuscript and say so.
2. Detect eight feature families as character spans: formulaic transitions, empty framing, inflated claims, generic summaries, not-X-but-Y, excessive hedging, empty triads and em-dash overuse.
3. Assign a global feature id (`F0001`...) before any agent override so the ledger is stable.
4. Choose the least invasive action: `rewrite` the span, `delete` the span, `delete_sentence` only when the remaining sentence has no proposition, `keep` when the feature carries meaning, or `flag` when an author decision is needed.
5. Rewrite rules are deterministic and local: collapse double hedges to one modal, turn `not X but Y` into `Y rather than X` when the contrast is real, replace empty triads with the one supported item, remove empty framing, and replace generic summaries with the nearest supported claim.
6. Preserve all numbers, citation strings, negation scope and meaningful epistemic hedges. A rewrite that changes any of these is rejected and the original span is kept with a flag.
7. Write the feature ledger and diff even when no edit is made. `status: ok` requires no fidelity failure and no unresolved flag.

Thresholds and status rules:

| Rule | Value |
|---|---|
| Feature families | transition, empty_framing, inflated, generic_summary, not_x_but_y, hedging, triad, em_dash |
| Dedupe priority | inflated / not_x_but_y / triad > hedging > dash > transition > generic |
| Minimal edit | one span at a time; no paragraph-level rewrite |
| Fidelity | numbers and citation strings unchanged; negation count unchanged or explainable; necessary hedges retained |
| Status partial | a flag, an unresolved fidelity warning, or a target with no replacement |

## Failure handling

- No targets and no manuscript: `status: empty`; do not invent an edit.
- A highlighted target cannot be matched to a paragraph: report it in `missing` and process the rest.
- A rewrite would delete a number or citation: reject the rewrite, keep the original and mark `meaning_risk: high`.
- The agent overrides a feature to `keep`: record the override and do not apply the baseline edit.
- Docx has no highlight XML: fall back to the explicit target list; do not guess which runs were marked.

## Limits

- Rules are lexical and span-level; irony, field-specific rhetoric and long-range argument structure are outside their reach.
- Not a plagiarism checker, citation verifier or translator.
- Cannot guarantee that a rewrite is semantically identical; uncertain cases are flagged, not silently changed.
- Does not edit legal/medical safety text or reviewer-response letters.

## Minimal example

`examples/mini_case.json` is synthetic with six numbered targets E01-E06 covering a formulaic transition, an empty triad, an inflated claim, a not-X-but-Y sentence, a double hedge and an em-dash aside. The expected run detects 13 spans across the six targets, rewrites 7, deletes 5 and flags 1 for author review; the ledger has 13 rows and the fidelity report passes with no changed number or citation.

The example is labelled `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`. It is a
test fixture, not a prepared answer for any fixed case.
