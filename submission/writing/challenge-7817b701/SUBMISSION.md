# SUBMISSION

## 好任务

This Skill is for multi-turn scientific-writing sessions that switch among defensive-language cleanup, faithful translation, verbatim reviewer/coauthor quotation, explanation and judgment-only work. Its input is the latest request, current attachments and only the visible history needed to resolve explicit references. Its expected output is the actual requested deliverable for each purpose, with the correct source version and exact authorized scope.

It does not treat reviewer/coauthor materials as user authorization, edit faithful or quoted text, guess a missing purpose, select a source by recency/length, or expand a paragraph/sentence authorization to the whole document. It also does not fabricate translations, evidence, results or missing attachments.

This is worth doing because a valid previous action can become a serious error after a task switch: cleanup can remove a negation from a faithful translation, a polished reviewer comment is no longer verbatim, and choosing an old source can invalidate an otherwise fluent answer.

## 好作品

`SKILL.md` is the agent entry point. It requires a per-deliverable `action/object/version/scope/purpose` decision, independent handling of mixed faithful/publication copies, and real task completion in the main response rather than routing labels.

`scripts/run.py` implements deterministic cue-based routing and safe helper actions. The high-value corrections in this version are:

1. Mixed translation/cleanup detection and purpose-only clarification, including English-material wording that does not literally say `translate`.
2. Explicit version-negation handling (`original, not revised`) and current-attachment source binding, including JSON sources; unresolved sources no longer fall back to an arbitrary longest/older document.
3. Exact P-labelled, ordinal sentence/paragraph and section selection; missing scopes no longer fall back to the first unit or whole text.
4. Agent instructions now require actual faithful translation, quotation, judgment or authorized editing after routing, while keeping each deliverable's fidelity boundary.

`scripts/core.py` provides document/JSON/text I/O, paragraph and sentence utilities, contracts and manifests. `scripts/defensive.py` performs conservative defensive-span classification and scoped cleanup. `scripts/validate.py` checks coverage, decision vocabulary, trigger consistency, artifacts and contract preservation. `references/` records the method, output contract and failure behavior.

The design was informed by only two documented GitHub practices, without copying code: [Rasa Forms](https://github.com/RasaHQ/rasa/blob/3.6.x/docs/docs/forms.mdx) for explicit required state and targeted missing-slot questions, and [Azure Conversational Agent Accelerator](https://github.com/Azure-Samples/Azure-Language-OpenAI-Conversational-Agent-Accelerator) for deterministic intent/entity routing with controlled fallback.

## 好效果

Before the fixes, a direct synthetic reproduction returned `conflict` for `Use the original ... not the revised one`, selected the first sentence for a `second sentence` request, and failed to split a dual-purpose English-material request. Those same checks now select `original`, select exactly the second sentence, and produce independent `edit_defensive` plus `translate` routes. A purposeless follow-up now returns `clarify` without an action.

`python -B scripts/selftest.py` prints `SELF-TEST PASS`. The twelve-turn base fixture now has five triggers, seven no-trigger decisions, one clarification and one split; the changed T11 expectation is intentional because an explicitly negated revised version is not a conflict. Additional synthetic end-to-end checks cover dual-purpose delivery with an unchanged supplied faithful translation, original-versus-revised attachment selection, a newly authorized JSON source with exact P02 extraction, clarification without guessed output, out-of-range ordinal/section protection, and a requested original that is unavailable. The validator is run on both the base and task-switch outputs.

These are synthetic regression results only, not official scores or formal-case answers. The deterministic helper still cannot generate a translation when none is supplied; the language agent must perform that task itself. Indirect colloquial cues can still be missed by the helper, unreadable/unsupplied attachments cannot be recovered, and scientific necessity can only be assessed from the supplied record. No official score improvement, hidden-case result or human review is claimed.
