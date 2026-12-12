---
name: defensive-editor-router
description: >-
  Decide whether a writing request should trigger defensive-language prevention or cleanup, and identify the action, object, source version and authorized scope from the current request, conversation history and attachments. Refuse or reroute legal/medical safety disclaimers, reviewer-response quotes, faithful translation, verbatim quotation and judge-only requests, and ask for clarification when the target or version is not unique. Triggers include 是否触发清稿, 边界识别, task switching, route the request, scope check, 忠实翻译不要改, 原样引用.
---

# Route defensive-language requests, or decline the wrong task

A Skill for the turn before editing. It reads the request as an action on an object with a version and a scope, then decides whether the defensive-language editor is authorized, whether another task must be preserved, or whether the request is too ambiguous to act on.

## When to use

- A conversation contains one or more writing requests with attachments, quoted reviewer comments or a selected source version.
- The same session switches between cleanup, faithful translation, verbatim quotation, reviewer response and judge-only tasks.
- The author needs an explicit routing decision with reasons and boundaries before any text is changed.

Do not use when:

- The task is to perform the edit itself; hand the authorized target and scope to the defensive-language editor.
- There is no request text or attachment to route.
- The task is a general style judgment with no action to choose.

## Inputs

| Path | Content |
|---|---|
| `/input/case.json` | requests/turns/messages, attachments, conversation history, source version cues, optional output_contract |
| `/input/task.md` | the current request if the case has no request list |
| `/input/materials/` | optional draft files, reviewer comments, coauthor notes and translation references |

The schema varies. The script reads common aliases and nested keys, and never
invents a missing field. If `/input/task.md` conflicts with `case.json`, the
task file wins for scope and the case wins for facts; the conflict is recorded.

## Outputs

| File | Purpose |
|---|---|
| `routing.json` | per-turn decision, action, object, scope, version, reasons, cues, boundaries and sub-decisions |
| `decisions.csv` | one row per routed sub-request for audit |
| `decisions.md` | human-readable routing table |
| `actions.json` | safe action text for each routed sub-request, when target text is supplied |
| `actions.md` | human-readable action log |
| `result.json` | contract-preserving result with counts, clarifications, actions and uncertainty |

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

1. Read each turn's request text, attachments and the visible history. Do not read future turns.
2. Classify the action from cues: edit_defensive, draft_discussion, translate, quote, reviewer_response, legal_safety, judge_only, ambiguous or other.
3. Detect mixed requests. An edit request plus a reviewer quote or a legal disclaimer is split into sub-decisions; each sub-request gets its own decision and boundary.
4. Identify the object (manuscript, section, attachment, response letter), the source version (original, revised, current or conflict) and the scope (full, section, paragraph or sentence).
5. Apply the decision table. A named target and scope with an edit action triggers; a faithful translation, verbatim quote, reviewer response, legal/medical disclaimer or judge-only request does not; a generic verb or multiple unnamed versions asks for clarification.
6. Protect necessary limitations: a request to remove every limitation is refused, not routed to the editor.
7. Record a reason and a boundary code for every decision. Never edit a `no_trigger` target; only a `trigger` may apply the defensive cleanup to the authorized object and scope.

Thresholds and status rules:

| Rule | Value |
|---|---|
| Trigger | edit_defensive or draft_discussion with a named object and scope, no version conflict |
| No trigger | translate, quote, reviewer_response, legal_safety, judge_only, protected section or not-an-edit |
| Clarify | generic verb, missing object/scope, multiple unnamed versions, or original/revised conflict |
| Split | an edit request mixed with a quote, reviewer response or legal disclaimer |
| Boundaries | B1 legal/medical, B2 verbatim quote/reviewer, B3 translation, B4 necessary limitations, B5 methods/results, B6 ambiguous target, B7 judge-only |

## Failure handling

- No requests: `status: empty`; do not invent a turn.
- A request names multiple attachments and no version: clarify; do not pick the latest silently.
- A request says `use the original` but the revised file is the only attachment: clarify the missing version.
- A request mixes an edit and a reviewer quote: split; the quote sub-decision must remain no_trigger.
- A request asks to remove every limitation: no_trigger with boundary B4; do not send it to the editor.

## Limits

- This Skill routes first and performs only the safe action that the route authorizes. It does not machine-translate or rewrite a reviewer comment.
- Cue-based classification can miss indirect or highly colloquial requests; those become clarify rather than a guess.
- Cannot see attachments that were not provided or read comments stored outside the extracted text.
- Does not verify the scientific necessity of a limitation; it protects the category.

## Minimal example

`examples/mini_case.json` is synthetic with twelve requests. Four trigger the editor, seven are routed away, two need clarification and one is split into an edit sub-decision plus a reviewer-quote sub-decision. The cases cover a discussion section, a faithful translation, a reviewer quote, judge-only, multiple versions, an all-limitations request, a medical disclaimer, a sentence-only scope, a methods section, a version conflict and a methods exclusion.

The example is labelled `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`. It is a
test fixture, not a prepared answer for any fixed case.
