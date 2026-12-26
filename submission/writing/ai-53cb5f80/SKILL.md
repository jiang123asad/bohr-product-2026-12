---
name: ai-feature-context-triage
description: "Judge whether each script-flagged or Word yellow-highlighted AI-like candidate expression in a scientific manuscript is a genuine editing problem (应修改 / revise) or a functional academic expression that must be preserved (应保留 / keep), protecting definitions, method order, clinical/applicability conditions, negation scope, measurement cross-validation, ethical/proposition boundaries, and evidence limitations without rewriting the manuscript or expanding beyond the candidate list. Triggers: AI 特征判别, 语境判别, 是否构成编辑问题, 黄色高亮候选, 应修改, 应保留, contextual triage, revise or keep."
---

# Contextual Triage of Script-Flagged AI-Like Expressions (v3.0 Zero-Clobber)

Separates a formal script-pattern match from a genuine editing problem in scientific writing. Every assigned candidate receives a **strict binary verdict** (`应修改` / `revise` vs `应保留` / `keep`), observed expression features, contextual academic function, traceable manuscript evidence (paragraph/section + verbatim quote), protected elements, and a concrete handling direction — **never rewriting manuscript prose and never expanding beyond the assigned candidate anchors**.

## When to use

- A manuscript (Word `.docx` with yellow-highlighted candidate anchors `<w:highlight w:val="yellow"/>`, yellow shading, bookmarks, comments, or an explicit script candidate list) is supplied alongside edit-scope/lock instructions.
- You must evaluate each candidate in both local (`-2..+2` paragraphs) and distant global manuscript context (research proposition, study design, clinical/ecological/sociological evidence limits, ethical boundaries).
- Do **not** use when asked to produce a rewritten manuscript draft, or when neither candidate anchors nor a manuscript exist.

## Inputs & Outputs

| Direction | Path | Purpose |
|---|---|---|
| Input | `/input/case.json` or `/input/input.json` (or `/input`) | Case ID, candidate list / Word `.docx` reference, author edit scope & lock rules, optional `output_contract` |
| Input | `/input/task.md`, `common/task-instruction.txt`, `common/output-requirements.md` | Task instructions and unified outer field specifications |
| Input | `/input/**/*.docx` / `materials/*` | Complete Word `.docx` manuscript with yellow-highlighted candidate anchors |
| Work | `/app/work/briefing.md`, `/app/work/full_manuscript.md` | Complete OOXML-extracted candidate anchor table + full manuscript marked with `<<<CANDIDATE ID: ...>>>` |
| Output | `/app/output/result.json` | Unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`) + 1-to-1 `decisions`, `counts`, `scope`, `reproducibility_record`, and 100% of `output_contract` fields |
| Output | `/app/output/decision_table.csv`, `decision_table.md`, `decisions.json`, `validation.json` | Auditable per-candidate tables and independent validation report |

## Mandatory 3-Step Zero-Clobber Workflow

### Step 1 — Non-Destructive OOXML Forensic Intake (`--stage intake`)

Run `--stage intake` first. It extracts every Word `.docx` yellow-highlighted anchor, comment, bookmark, and numbered paragraph into `/app/work/briefing.md` and `/app/work/full_manuscript.md` **without prematurely writing `/app/output/result.json`**:

```bash
SKILL_DIR=/skills/weekly-skill
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --stage intake
```

### Step 2 — Full-Manuscript Contextual Analysis & Judgment Authoring

Read **both** `/app/work/briefing.md` AND `/app/work/full_manuscript.md` completely (do not judge from isolated snippets—distant sections establish the research proposition, observational vs. interventional design, clinical subgroups, and ethical constraints!).

Write `/app/work/enrichment.json` covering **every** assigned `candidate_id` 1-to-1 with genuine contextual reasoning:

```json
{
  "summary": "对本案例全部候选完成结合全文研究设计与论证边界的二元语境判别，严格保护关键定义、方法顺序与证据限定，不输出改写稿。",
  "decisions": [
    {
      "candidate_id": "C01-1",
      "verdict": "应保留",
      "binary_verdict": "keep",
      "observed_features": ["“并非…而是…”对比否定结构"],
      "context_function": "界定临床适用人群与否定排除范围",
      "evidence": "定位 P004（2. 临床适用边界）：原句“并非适用于全部重症患者，而是仅限于血流动力学稳定亚组”与后文排除标准直接呼应，承担核心适应证限定。",
      "protected_elements": ["临床适用亚组条件", "否定排除范围"],
      "handling_direction": "完整保留原表达；必须保护其中的否定排除范围与亚组限定条件，不得删减或改写为无条件结论。"
    },
    {
      "candidate_id": "C01-2",
      "verdict": "应修改",
      "binary_verdict": "revise",
      "observed_features": ["段首“值得注意的是，”元话语套话及空泛程度并列"],
      "context_function": "无增量信息的起首包装，不承担因果、定义或范围限定",
      "evidence": "定位 P006（3. 讨论）：句首“值得注意的是”删去后不影响其后随机对照试验效应量与随访时长命题。",
      "protected_elements": ["样本量与随访期数值", "原始对照方向"],
      "handling_direction": "建议删去无信息套话起首并收紧空泛修饰；处理时必须完整保留句中的效应量数值、随访时间及适用条件，不改写科学主张。"
    }
  ],
  "contract_fields": {},
  "uncertainties": []
}
```

Then build all synchronized deliverables (`/app/output/result.json`, `decision_table.csv`, `decision_table.md`, `decisions.json`) via `--stage finalize`:

```bash
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --enrich /app/work/enrichment.json \
  --stage finalize
```

### Step 3 — Independent Validation

```bash
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

Fix any reported error and re-run until `ok: true` with `0` errors.

## Contextual Decision Rubric & Severe-Injury Protection

| Category | Contextual Diagnostic Criterion | Required Binary Verdict & Handling Rule |
|---|---|---|
| Formal definitions (`正式定义`) | Fixes concept/variable extension (`定义为`, `是指`, theoretical construct definition) | **`应保留` (`keep`)** — protect terminology and scope boundary |
| Method steps & sequence (`方法步骤与顺序`) | `首先/其次/最后` or numbered steps encoding real experimental, statistical, or sociological workflow order | **`应保留` (`keep`)** — never flatten real procedural order |
| Clinical / applicability conditions (`适用条件与范围`) | Subgroup prerequisites, contraindications, habitat/scale conditions (`仅在…条件下`) | **`应保留` (`keep`)** — deleting conditions causes severe injury |
| Negation & contrast scope (`否定与排除范围`) | `并非X而是Y` / `not X but Y` distinguishing non-causal association or rejected mechanisms | **`应保留` (`keep`)** — protect exact negated proposition |
| Evidence limits & cross-validation (`证据限定与测量互证`) | Observational/cross-sectional caveats, multi-indicator corroboration (`遥感与样方互证`), sample limits | **`应保留` (`keep`)** — preserve epistemic calibration and corroboration |
| Core proposition & ethics (`核心命题与伦理边界`) | Research hypotheses, IRB/informed-consent/anonymization rules, respondent protection | **`应保留` (`keep`)** — protect ethical and propositional commitments |
| Author-locked spans (`作者锁定要求`) | Text or paragraphs explicitly locked in `input.json` / task instructions | **`应保留` (`keep`)** — enforced deterministically by lock guard |
| Empty meta-discourse (`无信息套话包装`) | `值得注意的是`, `众所周知`, `注入新活力`, purely decorative transitions adding zero constraint | **`应修改` (`revise`)** — trim wrapper only; list core facts in sentence that must stay |
| Mechanical buzzword triads (`无实指机械并列`) | `全方位、多层次、宽领域` without corresponding distinct measurements or analytical dimensions | **`应修改` (`revise`)** — remove ungrounded slogans; retain measured variables |
| Unsupported value inflation (`无据价值拔高`) | `史无前例`, `彻底解决`, promotional exaggeration beyond study design | **`应修改` (`revise`)** — calibrate tone to actual study scope; preserve real contribution |
| Over-extrapolated prescriptions (`观察性研究过度外推处方`) | Jumping from observational/correlational data to mandatory universal management/policy bans | **`应修改` (`revise`)** — downgrade prescriptive overclaim while keeping observed correlation & boundary |

## Failure Handling & Limits

| Situation | Deterministic & Agent Behavior |
|---|---|
| No `.docx` highlights and no candidate list | `status: "empty"`, `missing: ["candidates"]`, zero fabricated items |
| Missing/corrupt input JSON | `status: "error"`, exact error logged, exit safely |
| Contiguous Word XML `<w:r>` runs highlighted yellow | Coalesced into one logical candidate anchor matching exact `candidate_id` |
| Enrichment omits a candidate or supplies non-binary label | Deterministic binary fallback fills gap + logs warning; `validate.py` verifies 1-to-1 binary coverage |
| Enrichment marks an author-locked span `应修改` | Lock guard overrides to `应保留` (`keep`) and records audit note in `uncertainties` |
| Enrichment includes replacement manuscript prose | Rewrite snippet stripped automatically; `rewritten_text` remains `null` |

**Limits**: Evaluates only the supplied candidate anchors against the provided manuscript and instructions; never rewrites full prose, never queries external networks, and never claims hidden benchmark scores. Synthetic verification (`examples/mini_case.json`, `examples/p01_dev_m02_record.json`) runs via `python -B "$SKILL_DIR/scripts/selftest.py"`.
