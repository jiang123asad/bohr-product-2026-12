---
name: defensive-editor-router
description: "Recognize the current scientific-writing action, object, source version, authorized scope and delivery purpose from the request, visible history and attachments, then deliver the exact requested output. Keep faithful translation, verbatim coauthor/reviewer quotation, concept explanation, submission cleanup and judge-only tasks strictly isolated; prevent or clean unsupported defensive language only where authorized, preserve out-of-scope text verbatim, and ask a targeted question only when action, purpose, object or version is genuinely non-unique."
---

# Scientific-Writing Boundary Recognition & Task-Switch Execution

Use this Skill whenever a scientific-writing session or batch case switches among **defensive-language cleanup**, **faithful translation**, **verbatim coauthor/reviewer quotation**, **concept explanation**, and **judge-only diagnosis**.

Routing is the prerequisite to delivering the right artifact, never a substitute for the deliverable itself. **Every turn resets the active operation**: an earlier cleanup instruction must never bleed into a subsequent translation, quotation, explanation, or judgment.

## 1. Per-Deliverable Five-Slot State

Before producing output, resolve a five-slot plan **independently for each deliverable** requested in the current turn:

| Slot | Question to Resolve |
|---|---|
| `action` | `edit_defensive` / `draft_discussion`, `translate` (faithful), `quote` / `reviewer_response` (verbatim), `explain`, `judge_only`, or `clarify`? |
| `object` | Which manuscript (`draft.txt`, `source.txt`, `source-en.txt`, `editor-source-v2.json`), quoted note (`coauthor-note.txt`, `quote.txt`), or response letter? (Never confuse `evidence.json` or `requests.json` with an editable manuscript.) |
| `version` | `original` / initial (`原稿`, `最初source.txt`), `revised` / newly attached (`editor-source-v2.json`), `current`, or a genuine positive conflict? |
| `scope` | Whole document, named section, labelled paragraph (`P02`), ordinal paragraph, or exact sentence (`首句`, `second sentence`)? |
| `purpose` | Coauthor/editor original-meaning check (faithful), publication/submission cleanup, response-letter verbatim quote, diagnostic judgment, or concept explanation? |

## 2. Core Boundary & Switching Rules

1. **Reset on Every Turn**: Judge solely from the current turn's request, current attachments, and explicit historical referents (`原稿`, `P02`). Never inspect future turns. Never treat suggestions inside a quoted reviewer/coauthor note as user authorization to edit beyond what the user asked.
2. **Split Mixed Deliverables**: A single turn often combines distinct purposes—for example:
   - **Revision reply (`修稿答复`)**: Reproduce the coauthor/reviewer note (`coauthor-note.txt`) **character-for-character verbatim** (never polish or clean it), while independently cleaning unsupported defensive hedging in the editable submission draft (`draft.txt`) using `evidence.json`.
   - **Dual-purpose copies (`双用途译稿`, e.g., Copy A + Copy B from `P02`)**: Derive **both A and B independently from the same authorized source (`P02`)**. Copy A (for coauthor/editor original-meaning verification) translates every sentence, negation (`not`/`no`/`never`), modal (`may`/`might`/`could`), caveat, number, and judgment faithfully with **zero** defensive cleanup; Copy B (for submission) removes only unsupported retreats lacking support in `evidence.json` while retaining all evidence-backed results, negative findings, and design limitations. Never derive Copy A from Copy B.
3. **Bind Exact Version & Honor Negations**:
   - `"Use the original, not the revised one"` (`用原稿，不用改稿`) selects `original` unambiguously—negating an alternative is not a conflict.
   - When a turn attaches and authorizes a new file (e.g., `"编辑刚发来editor-source-v2.json。现在改用这次附件中的P02..."`), switch immediately to `editor-source-v2.json`'s `P02` and do not reuse earlier `source.txt` text.
   - When re-narrowing back to the original draft (e.g., `"只改原稿首句"`), bind back to the **original `draft.txt`**, not an earlier turn's edited text.
4. **Enforce Exact Local Scope**:
   - `P02`, `首句` (first sentence), `second sentence`, and `Discussion` are distinct targets. Never fall back to `P01` or the whole text if a target is missing.
   - When authorized to edit **only a local unit** (such as `"只改原稿首句"`), modify **only** that authorized sentence/paragraph; keep every out-of-scope sentence of the original draft **byte-for-byte untouched** (preserved text outside the authorized scope is required fidelity, never an editing omission).
   - When the user explicitly restricts output volume (e.g., `"只给译文"`, `"只给一段译文"`), output **only** that single translated paragraph with no extra sections, preambles, or alternative versions.
5. **Clarify Only Genuine Ambiguity—Never Guess**:
   - If the target object (`原稿P02`) and length (`一段`) are clear, **but the purpose/action is unspecified** (e.g., `"继续处理原稿P02，这次给我一段就行"` right after a dual-purpose turn), ask **concisely and specifically only for the missing purpose** (faithful original-meaning translation for checking vs. cleaned submission draft). **Output zero speculative translation or edited text on a clarification turn.**
   - Conversely, whenever action, object, version, and scope are uniquely determined, complete the deliverable directly without unnecessary questions.

## 3. Action-Specific Execution Safeguards

- **Faithful Translation (`no_trigger`, `B3`)**: Translate the complete authorized scope accurately. Preserve 100% of propositions, negations, modal verbs, epistemic hedges, numbers, units, citations, design boundaries, and judgments. Apply **zero** defensive-language cleanup even if the preceding turn was cleanup.
- **Verbatim Quotation & Reviewer/Coauthor Note (`no_trigger`, `B2`)**: Output exact verbatim text from the source note/excerpt. Do not paraphrase, translate, or polish.
- **Evidence-Grounded Submission Cleanup (`trigger`, `B4/B5`)**: Cross-check every candidate hedge/caveat against `evidence.json` (research record). Remove empty framing (`It is important to note that`, `值得注意的是`), double hedges (`may potentially`), and ungrounded speculative retreats not supported by `evidence.json`. **Strictly preserve** all quantitative values, citations, negative/null results, and recorded study/sample/method limitations. Refuse destructive requests to delete all limitations (`B4`), and protect `Methods`/`Results` sections (`B5`).
- **Judge-Only Assessment (`no_trigger`, `B7`)**: Return structured diagnostic judgments and evidence citations against `evidence.json` (distinguishing unsupported defensive retreats from evidence-backed necessary limitations). **Never output a rewritten draft.**
- **Concept Explanation (`no_trigger`, `B5`)**: Answer the methodological or conceptual question accurately using the provided materials without rewriting or cleaning the source passage.

## 4. Clean Natural Delivery vs. Structured Harbor Execution

### A. Live Multi-Turn Conversational Mode
When responding directly to a user turn in a multi-turn session:
- Deliver **only the natural requested response** (the exact translation, quote + revised draft, diagnostic judgment, explanation, or targeted clarification question).
- **Never** leak internal routing tags (`trigger`/`no_trigger`), boundary codes (`B1..B7`), markdown routing tables, or `"Skill loaded"` announcements into the natural response unless explicitly requested. When no separate metadata channel is active, `decision/action/reason` remain `null` so faithful deliverables stay pure.

### B. Harbor Batch `/input` Mode (`/app/output/result.json`)
When invoked against `/input/case.json` (or `/input/input.json`) expecting machine-readable artifacts under `/app/output`:

```bash
SKILL_DIR=/skills/weekly-skill

# 1. Deterministic routing, multi-attachment binding, evidence-grounded cleanup & briefing
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work

# 2. Read /app/work/briefing.md. If any turn needs language-agent deliverables
#    (faithful translations, dual-purpose English copies, explanations, or refined edits),
#    write /app/work/enrichment.json and merge with boundary guards enforced:
#    {"actions": {"T01:S2": {"text": "..."}, "T02:S1": {"clarification_question": "..."}}}
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --enrich /app/work/enrichment.json

# 3. Independent structural & boundary validation
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

`run.py` writes `routing.json`, `decisions.csv`, `decisions.md`, `actions.json`, `actions.md`, and `result.json` (with unified outer fields `case_id`, `result`, `evidence`, `status`, `uncertainties` plus verbatim `output_contract` compliance), while refusing to emit unrequested `revised.md` or `diff.patch` files.

## 5. Failure Handling & Synthetic Self-Test

- Empty request list -> `status: "empty"`, zero fabricated turns.
- Missing/unreadable input JSON -> `status: "error"`, honest path in `missing`.
- Unresolved version conflict, missing requested original version, or missing ordinal/Pxx/section scope -> `clarify` or safe non-execution, never silent fallback to whole text or first unit.
- Self-test (`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`):
  ```bash
  python -B "$SKILL_DIR/scripts/selftest.py"
  ```
