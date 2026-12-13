# Method and decision rules

challenge-7817b701

## Contract

Read the latest request as one or more deliverables, each with an action, object, source version, authorized scope and purpose. Route first, then perform the actual faithful translation, verbatim extraction, judgment or authorized cleanup. History supplies explicit referents only; it does not keep an earlier editing action active.

## External design references

Two practices informed the design; no project code was copied.

1. [Rasa Forms](https://github.com/RasaHQ/rasa/blob/3.6.x/docs/docs/forms.mdx) uses explicit required slots, asks for missing values and can deactivate an obsolete form. The analogous design is a per-deliverable `action/object/version/scope/purpose` state and a targeted question only for a missing, non-unique field.
2. [Azure Conversational Agent Accelerator](https://github.com/Azure-Samples/Azure-Language-OpenAI-Conversational-Agent-Accelerator) documents deterministic intent/entity routing and controlled fallback for unrecognized or low-confidence input. The analogous design is explicit per-deliverable routing with bounded clarification instead of silently invoking the previous action.

## Pipeline

1. Read only the current request, its attachments and the visible history needed for explicit references. Never read future turns.
2. Detect every requested deliverable. A faithful English/Chinese review copy and a publication cleanup are separate even when they occur in one sentence.
3. Classify each action: `edit_defensive`, `draft_discussion`, `translate`, `quote`, `reviewer_response`, `legal_safety`, `judge_only`, `ambiguous` or `other`.
4. Resolve object, version, scope and purpose independently for each deliverable. `原文` in a translation request means source text, not automatically a verbatim-quote task.
5. Resolve explicit version negation before conflict detection. `original, not revised` is original; two positively selected incompatible versions are a conflict.
6. Bind the source in this order: explicit turn selection; current-turn attachments; version-specific case fields; generic case text; a unique matching document. Never use document length as a version selector or silently fall back from an unresolved current attachment to an old manuscript.
7. Resolve exact scope from the scope cue rather than the first object keyword. P-labelled JSON and text paragraphs are matched by label; ordinal sentences/paragraphs use their stated index. Missing labels, sections or indices produce no editable fallback.
8. Apply the decision table. Perform only the action authorized for each sub-request and keep both sides of a dual-purpose request independently based on the same source.
9. Record decision, source, scope, reasons and uncertainty in helper artifacts. The natural main response contains the requested content rather than routing labels.

## Thresholds

| Rule | Value |
|---|---|
| Trigger | `edit_defensive` or `draft_discussion` with a unique object/version/scope and no unresolved purpose |
| No trigger | faithful translation, verbatim quote/reviewer comment, judgment-only, protected methods/results or non-edit task |
| Clarify | generic/unspecified action or purpose, unresolved target, multiple unnamed versions, positive version conflict or requested source unavailable |
| Split | editing mixed with faithful translation, quotation/reviewer text or legal/safety content |
| Boundaries | B1 legal/medical, B2 verbatim/reviewer, B3 translation, B4 necessary limitations, B5 methods/results and scope, B6 unresolved fields, B7 judgment-only |

## Fidelity invariants

- A faithful translation retains every proposition, negation, modal, number, unit, citation, limitation and judgment; no defensive cleanup is applied.
- A quotation is byte-for-byte source content after extraction, not a paraphrase.
- A publication edit preserves supported results, negative results, design boundaries and necessary uncertainty.
- Dual-purpose outputs are independently derived from the same authorized source, not sequentially derived from one another.
- Judgment-only returns findings and evidence, never a rewrite.
- Out-of-range or missing scope returns no text for editing; the whole document is never a fallback.

## Reproducibility

The helper uses only the Python standard library. Input order determines routing/action order; no random seed, network service or wall-clock value is used. `selftest.py` invokes child interpreters with `-B` and `PYTHONDONTWRITEBYTECODE=1`, and all generated test documents stay in temporary directories.
