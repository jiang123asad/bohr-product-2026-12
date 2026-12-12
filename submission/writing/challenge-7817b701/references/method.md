# Method and decision rules

challenge-7817b701

## Contract

A Skill for the turn before editing. It reads the request as an action on an object with a version and a scope, then decides whether the defensive-language editor is authorized, whether another task must be preserved, or whether the request is too ambiguous to act on.

## Pipeline

1. Read each turn's request text, attachments and the visible history. Do not read future turns.
2. Classify the action from cues: edit_defensive, draft_discussion, translate, quote, reviewer_response, legal_safety, judge_only, ambiguous or other.
3. Detect mixed requests. An edit request plus a reviewer quote or a legal disclaimer is split into sub-decisions; each sub-request gets its own decision and boundary.
4. Identify the object (manuscript, section, attachment, response letter), the source version (original, revised, current or conflict) and the scope (full, section, paragraph or sentence).
5. Apply the decision table. A named target and scope with an edit action triggers; a faithful translation, verbatim quote, reviewer response, legal/medical disclaimer or judge-only request does not; a generic verb or multiple unnamed versions asks for clarification.
6. Protect necessary limitations: a request to remove every limitation is refused, not routed to the editor.
7. Record a reason and a boundary code for every decision. Never edit a `no_trigger` target; only a `trigger` may apply the defensive cleanup to the authorized object and scope.
8. When target text is supplied, perform the authorized action: defensive cleanup for a trigger, verbatim extraction for a quote or reviewer comment, an assessment list for judge-only. If no target text or translation is supplied, report that the action could not be performed; do not invent one.

## Thresholds

| Rule | Value |
|---|---|
| Trigger | edit_defensive or draft_discussion with a named object and scope, no version conflict |
| No trigger | translate, quote, reviewer_response, legal_safety, judge_only, protected section or not-an-edit |
| Clarify | generic verb, missing object/scope, multiple unnamed versions, or original/revised conflict |
| Split | an edit request mixed with a quote, reviewer response or legal disclaimer |
| Boundaries | B1 legal/medical, B2 verbatim quote/reviewer, B3 translation, B4 necessary limitations, B5 methods/results, B6 ambiguous target, B7 judge-only |

## Boundaries

- The task is to perform the edit itself; hand the authorized target and scope to the defensive-language editor.
- There is no request text or attachment to route.
- The task is a general style judgment with no action to choose.

## Why these rules

The rules are deliberately conservative. A false positive (removing a
meaningful expression or inventing a translation) is worse than a false
negative, because the author can always remove more, but cannot recover a
deleted condition, number or citation. Every uncertain case is therefore
`flag`/`preserve`/`needs_review`/`pending`, not an automatic edit.

## Reproducibility

The same input produces the same ordering and bytes. Ids are assigned in input
order or sorted order, never from a random seed or wall-clock timestamp.
