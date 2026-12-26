---
name: ai-feature-context-triage
description: "Judge whether each script-flagged or Word yellow-highlighted AI-like candidate expression in a scientific manuscript is a genuine editing problem (应修改 / revise) or a functional academic expression that must be preserved (应保留 / keep), protecting definitions, method order, clinical/applicability conditions, negation scope, measurement cross-validation, ethical/proposition boundaries, and evidence limitations without rewriting the manuscript or expanding beyond the candidate list. Triggers: AI 特征判别, 语境判别, 是否构成编辑问题, 黄色高亮候选, 应修改, 应保留, contextual triage, revise or keep."
---

# Contextual triage of script-flagged AI-like features

Separates a formal script-pattern match from a real editing problem in scientific writing. Every assigned candidate receives a **strict binary verdict** (`应修改` / `revise` vs `应保留` / `keep`), observed surface features, contextual academic function, traceable manuscript evidence, protected elements, and a concrete handling direction — **never rewriting manuscript prose and never expanding beyond the supplied candidate anchors**.

## When to use

- A manuscript (including Word `.docx` with yellow-highlighted candidate anchors `<w:highlight w:val="yellow"/>`, bookmarks, comments, or a script candidate list) is supplied, and the task asks which flagged candidates constitute genuine editing problems.
- You must protect expressions carrying formal definitions, method steps/order, clinical/applicability conditions, negation scope, multi-indicator measurement cross-validation, ethical/proposition boundaries, or evidence/conclusion limits.
- You need unified outer output fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`) and full `output_contract` compliance.

Do not use when:

- The task asks for a rewritten manuscript draft (this Skill outputs editing triage decisions only, never replacement prose).
- No candidate list, no highlighted anchors, and no manuscript are supplied.

## Inputs

| Path | Content |
|---|---|
| `/input/case.json` or `/input/input.json` | case id, optional script candidate list, author edit scope, locked requirements, terminology/design notes, optional `output_contract` |
| `/input/task.md` & `common/*` | `task.md`, `common/task-instruction.txt`, `common/output-requirements.md` |
| `/input/**/*.docx` / `materials/` | Word `.docx` manuscript with yellow-highlighted candidate spans (`<w:highlight w:val="yellow"/>`), comments, bookmarks, or `.md`/`.txt`/`.json` materials |

## Outputs

All outputs are written under `/app/output`:

| File | Purpose |
|---|---|
| `result.json` | unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`) + `decisions`, `candidates`, `counts`, `reproducibility_record`, and 100% of `output_contract` fields |
| `decision_table.csv` | 1-to-1 per-candidate table: `candidate_id`, `verdict` (`应修改`/`应保留`), `binary_verdict` (`revise`/`keep`), `observed_feature`, `context_function`, `locator`, `evidence`, `protected_elements`, `handling_direction` |
| `decision_table.md` | human-readable contextual triage report |
| `decisions.json` | machine-readable per-candidate decision records |
| `validation.json` | independent structural, binary, coverage, lock, and boundary verification report |

## Mandatory 3-Step Execution Workflow

Run all three steps in order so deterministic Word XML anchor extraction, full-context semantic judgment, and strict boundary guards work together:

### Step 1 — Forensic Anchor Extraction & Deterministic Baseline

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage prepare
```

*(If `/input/case.json` is absent and `/input/input.json` or `/input/cases/C01/input.json` is used, pass `--input /input`.)*

This parses Word `.docx` XML (`word/document.xml`, `word/comments.xml`, `word/styles.xml`), aligns 1-to-1 with the assigned candidate list or yellow-highlighted spans, writes an immediate valid `/app/output/result.json`, and generates `/app/work/briefing.md` plus `/app/work/enrichment_template.json`.

### Step 2 — Full-Context Judgment & Contract Enrichment

Read `/app/work/briefing.md` (and `common/task-instruction.txt` / `common/output-requirements.md` if listed). Inspect every candidate in its local (`-2..+2` paragraphs) and global manuscript context (research proposition, study design, observational vs interventional evidence, clinical/ethical boundaries, and author locks). Write `/app/work/enrichment.json`:

```json
{
  "decisions": [
    {
      "candidate_id": "C01-1",
      "verdict": "应保留",
      "binary_verdict": "keep",
      "observed_features": ["“非X而Y”对比否定句式"],
      "context_function": "界定临床适用人群与否定排除范围",
      "evidence": "见 P004（2. 临床证据边界）所在句及后文亚组限制，该对比排除重症禁忌人群，并非空泛修辞。",
      "protected_elements": ["临床适用人群边界", "否定排除范围"],
      "handling_direction": "应予完整保留；必须保护其中的临床适用条件与排除边界，不得删改或弱化。"
    }
  ],
  "contract_fields": {},
  "uncertainties": []
}
```

Then merge and guard-check:

```bash
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --enrich /app/work/enrichment.json \
  --stage finalize
```

### Step 3 — Independent Validation

```bash
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

`validate.py` exits `0` only when every assigned `candidate_id` appears exactly once, every verdict is strictly binary (`应修改`/`revise` or `应保留`/`keep`), no rewrite exists, and all unified outer fields + `output_contract` fields are populated.

## Contextual Decision Rubric & Severe-Injury Guard

1. **Formal Hit != Editing Problem**: Numbered sequences (`首先/其次/最后`), contrastive negations (`并非…而是…` / `not X but Y`), transitions (`然而/因此`), or parallel nouns are **never** judged wrong merely for matching a pattern.
2. **Must Preserve (`应保留` / `keep`) — Severe-Injury Protection**:
   - **Formal definitions (`正式定义`)**: Core concept/variable definitions whose wording fixes scope.
   - **Method sequence (`方法步骤与顺序`)**: Ordered experimental, statistical, or analytical steps (`先混杂校正、再多源互证`).
   - **Applicability & clinical conditions (`适用条件与临床范围`)**: Subgroup limits, dosage/precipitation/cohort prerequisites.
   - **Negation scope (`否定范围`)**: Distinguishing tested hypotheses or non-causal associations from rejected alternatives.
   - **Evidence & conclusion boundaries (`证据限定与测量互证`)**: Observational/cross-sectional caveats, sample-size limits, multi-indicator cross-validation (`测量互证`), ethical/privacy boundaries (`伦理边界`), and core research propositions (`研究命题`).
   - **Author-locked spans (`作者锁定要求`)**: Any span locked by the author or task instructions.
3. **Must Revise (`应修改` / `revise`) — Genuine Editing Problems**:
   - **Empty meta-discourse packaging (`无信息包装`)**: Formulaic throat-clearing (`值得注意的是，`, `众所周知，`, `注入了新的活力`) carrying zero semantic constraint.
   - **Mechanical abstract triads (`机械三连`)**: Three coordinated buzzwords (`全方位、多层次、宽领域`) without distinct measured referents in the study.
   - **Unsupported value inflation (`无据拔高`)**: Promotional claims (`史无前例`, `重大而深远的时代意义`) unsupported by local evidence.
   - **Over-extrapolated management/policy prescriptions (`过度外推处方`)**: Deriving mandatory universal bans or causal prescriptions directly from observational/correlational data.
   - **Stacked double hedging / dash clutter (`双重退让或标点堆砌`)**: Redundant modal stacking (`may potentially`) where one modal preserves epistemic caution.
   - **Handling direction rule for `应修改`**: Always specify **(a) exact redundant/overclaimed element to trim or calibrate** AND **(b) exact core facts, numbers, conditions, or boundaries in the sentence that MUST remain intact (`不可丢失信息`)** — never output a rewritten draft!

## Failure handling & limits

- No candidate anchors and no candidate list: `status: empty`; zero candidates fabricated.
- Missing manuscript context for an explicit candidate ID: judge conservatively, record `uncertainties`, and keep `status: partial`.
- Locked span marked `应修改` in enrichment: automatically overridden to `应保留` by the lock guard and logged in `uncertainties`.
- Synthetic verification only in `examples/mini_case.json` and `examples/p01_dev_m02_record.json` (`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`).
