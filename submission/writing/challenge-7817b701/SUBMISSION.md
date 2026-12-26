# SUBMISSION

## 好任务

This Skill addresses boundary recognition and task switching in multi-turn scientific-writing conversations (`challenge-7817b701`), where successive requests switch among defensive-language cleanup, faithful translation, verbatim reviewer/coauthor quotation, concept explanation, and judge-only assessment. Its input is the current turn's request, current attachments (including manuscript texts, quoted notes, and structured research evidence such as `evidence.json`), and only the visible conversation history needed to resolve explicit referents. Its output is the exact requested deliverable for each sub-task under the authorized source version and exact scope.

It explicitly declines to: treat suggestions inside quoted reviewer/coauthor notes as user authorization to edit; clean or paraphrase faithful translations and verbatim quotes; modify prose outside a narrowed sentence/paragraph scope; guess an unspecified purpose when a follow-up is genuinely ambiguous; or fabricate translations, research evidence, numbers, or missing attachments.

This task is critical because an operation that was helpful on Turn 1 becomes a severe fidelity error on Turn 2: continuing cleanup during a faithful translation strips negations and epistemic hedges, polishing a coauthor/reviewer quote corrupts a response letter, and failing to preserve out-of-scope sentences violates local editing authorization.

## 好作品

`SKILL.md` serves as the unified entry point for both live multi-turn conversational delivery and Harbor `/input` batch execution. It enforces a five-slot per-deliverable decision model (`action`, `object`, `version`, `scope`, `purpose`), strict isolation of mixed deliverables (e.g., verbatim coauthor note + cleaned submission draft, or independent faithful vs. submission English copies derived from the same `P02`), byte-for-byte preservation of out-of-scope text on narrowed re-authorizations (`只改原稿首句`), and clean natural prose delivery without leaking routing tags or tables when no separate metadata channel exists.

`scripts/run.py` implements deterministic routing, source binding, evidence-grounded defensive cleanup, `/app/work/briefing.md` generation, and guarded `--enrich` merging:

1. **Multi-attachment source separation & `input.json` / `requests.json` discovery**: Companion files (`evidence.json`, `requests.json`, and quote-only `coauthor-note.txt` files on non-quote routes) are separated from manuscript candidates so multi-attachment turns bind uniquely to the authorized manuscript (`draft.txt`, `source.txt`, `editor-source-v2.json`) while loading `evidence.json` into `defensive.classify_text()` for evidence-grounded triage.
2. **Mixed-deliverable splitting & targeted clarification**: Splits mixed revision-reply and dual-purpose English requests into independent routes sharing the authorized source, while routing purposeless follow-ups (`继续处理原稿P02，这次给我一段就行`) to `clarify` with zero guessed output.
3. **Version-negation & exact local-scope protection**: Resolves `original, not revised` without false conflicts, switches cleanly to newly attached JSON/text versions (`editor-source-v2.json`), extracts exact `Pxx` / ordinal sentences / sections without whole-text fallback, and computes both the edited unit and `full_text_with_scoped_edit` preserving out-of-scope sentences verbatim.
4. **Guarded `--enrich` & contract compliance**: Allows the language agent to supply faithful translations, explanations, and refined edits while enforcing hard guards (blocking guessed drafts on `clarify` turns, rewrites on `judge_only` turns, and tampering with verbatim quotes), and populates unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`) with zero-null `output_contract` preservation.

`scripts/core.py` provides UTF-8/DOCX/PDF/JSON discovery, sentence/paragraph segmentation, SHA-256 manifests, and contract preservation. `scripts/defensive.py` classifies necessary vs. redundant defensive spans against the supplied research record. `scripts/validate.py` independently verifies turn coverage, decision/route/boundary invariants, artifact hashes, and absence of unrequested full-manuscript rewrites. Design references (ideas only, zero copied code): [Rasa Forms](https://github.com/RasaHQ/rasa/blob/3.6.x/docs/docs/forms.mdx) and [Azure Conversational Agent Accelerator](https://github.com/Azure-Samples/Azure-Language-OpenAI-Conversational-Agent-Accelerator).

## 好效果

`python -B scripts/selftest.py` passes (`SELF-TEST PASS`) across all synthetic verification suites:

- **12-turn base routing suite**: 12 turns -> 13 sub-decisions (5 authorized triggers, 7 no-trigger routes covering faithful translation, reviewer quote, judge-only, all-limitations refusal, legal/medical safety, and protected Methods, 1 clarification, and 1 split turn), verified by `validate.py` with 0 errors.
- **Task-switch & version-switch suite**: Verifies independent dual-purpose (`edit_defensive` + `translate`) derivation on `source.txt` `P02`, purpose-only clarification with zero guessed output, `original, not revised` selection, and newly authorized `editor-source-v2.json` `P02` extraction.
- **Multi-attachment & narrowed-scope suite**: Verifies `coauthor-note.txt + draft.txt + evidence.json` separation, `evidence.json`-grounded retention of recorded single-batch design limitations alongside removal of empty framing, `--enrich` guard protection of verbatim coauthor quotes, `judge_only` non-editing diagnosis, `只改原稿首句` byte-for-byte preservation of out-of-scope sentences, `input.json` directory resolution, and zero-null `output_contract` compliance.

All checks above use synthetic fixtures (`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`). Limitations: the standalone Python helper does not machine-translate without language-agent enrichment; colloquial requests lacking recognizable cues default conservatively to `clarify`; unreadable or unsupplied attachments cannot be inspected; and scientific necessity is judged strictly from the supplied `evidence.json` / materials. No official benchmark score or hidden-case result is claimed.

Public repository link (`GITHUB_URL.txt`): https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/writing/challenge-7817b701
