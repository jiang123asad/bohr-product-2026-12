# SUBMISSION — 文献翻译（源文对齐双语）

作品：`source-aligned-paper-translator` Skill（`product-arena-01-5a9928c1`，Bohr Product 2026-12，Reading 03）。

## 好任务

文献翻译真正的难点不是“把句子译通”，而是译完之后还能核对：同一术语在标题、摘要、
正文、图注里是否始终一致；数字、单位、公式和文献编号是否原样保留；否定和限定条件
是否被译丢；作者原本谨慎的“may suggest”是否被译成“证明”。通用 Agent 容易给出一段
通顺但不可复核的译文：段落对不上原文、术语前后不一致、把“相关”译成“导致”。

这个任务值得做，因为译文会被用来做笔记、引用和二次写作。一个可复核的译文必须同时
满足：每段有稳定 id 与页码锚点；术语表真正被执行而不只是写在提示里；数字/单位/
引用/公式逐字保留；译不准或未译的部分单独列出。Skill 把这些固化成“分段 → 翻译 →
自动核验”的流程。

## 好作品

### 怎么用

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input --task /input/task.md --out /app/output --work /app/work --stage prepare

# Agent 阅读 translation-worksheet.md，把译文写入 /app/work/translations.json

python /skills/weekly-skill/scripts/run.py \
  --input /input --task /input/task.md --out /app/output --work /app/work --stage finalize

python /skills/weekly-skill/scripts/validate.py \
  --input /input --result /app/output/result.json \
  --report /app/output/validation.json
```

`prepare` 一定写出完整的 `partial` 结果与工作表，即使没有译文；`finalize` 合并译文
并做全量核验。Agent 只需一次翻译、一次修订，不需要几十轮调用。

### 关键设计

- **稳定分段**：标题 `h`、图注 `c`、正文句 `p`、参考文献 `r`；按阅读顺序编号，
  同输入同 id。每段带 page、bbox、section、source、char_span，译文可按 id 逐段回查。
- **术语表可执行**：来源依次为 case glossary、译者确认、缩写 `Full Name (ABC)`、
  重复名词短语。候选术语初始 `target: null`，是“待译问题”而不是自动翻译；一旦确认，
  源段含该术语时目标段必须使用该译名，否则报 `glossary_term_missing`。
- **数字/单位/引用/公式保护**：数字按多重集比较（NFKC、千分位、负号归一）；单位只在
  “紧跟数字”时识别（避免把冠词 A 当安培），要求逐字保留；`[12]`、`(Smith et al.,
  2020)`、`p = 0.03` 必须原样出现。
- **否定与语气核验**：源文有否定而译文无否定标记 → `negation_lost`（critical）；
  源文 `may/might/suggest/associated with` 等模糊限定，译文却出现“证明/证实/导致/
  显著增加”且无模糊词 → `strength_upgrade`（critical）。词边界匹配避免 `improve`
  命中 `prove`。
- **术语一致性**：同一术语全篇只允许一个目标形式；不同段出现不同译名 →
  `terminology_inconsistent`。
- **覆盖率诚实**：`coverage = 有译文的可译段 / 可译段`；未译段单独列在
  `untranslated.md`，不静默跳过；无译文文件时 `status: partial`，不伪造译文。
- **参考文献不译**：References 后的条目 `translatable: false`，保留原文与页码锚点，
  避免把作者名、期刊名、DOI 译坏。
- **校验独立**：`validate.py` 复核 segment 覆盖/唯一性、页码、计数、glossary、
  QA 计数、contract 原样保留与 artifact/source hash；结构错误 exit 1。

### 适用条件

适用于英文科研论文译成中文（或反向）、需要段落级对照与术语锁定的场景。不适用于
无源文的机器翻译、纯文学翻译、参考文献翻译，或要求“意译改写”的任务。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成 17 段英文源（含标题/摘要/方法/结果/图注/参考文献） | prepare 得到 17 个可译段、1 个参考文献段 |
| 故意错误译文 | 检出 `number_missing`（丢 0.03）、`unit_missing`（丢 mg/L）、`strength_upgrade`（“可能”译成“证明”）三类 critical |
| 修正后译文 | 17/17 段，`coverage: 1.0`，`status: ok`，0 critical |
| 数字/单位/引用/公式 | 目标段保留 `12`、`25`、`5`、`12.4`、`8.1`、`mg/L`、`s`、`min`、`[12]`、`(Smith et al., 2020)`、`p = 0.03`、`t = 0` |
| 术语表 | `widget -> 部件`、`relaxation time -> 弛豫时间` 在所有含该词的段中出现 |
| 否定保持 | “no significant” 类否定有对应中文否定标记；缺失时 `negation_lost` |
| 参考文献 | 保持 `translatable: false`，不译，不参与 QA |
| 独立校验 `validate.py` | `ok: true`，0 errors（文本输入仅有 bbox 缺失 warning） |
| 无译文分支 | `status: partial`，覆盖率 0，全部段列入 `untranslated.md` |
| 空源 | `status: empty`，不补造段落 |
| `output_contract` | 原样保留，`translation/glossary/untranslated/qa` 可识别键填充 |
| 示例 mini case | 4 段（3 可译 + 1 参考文献），correct translation 后 `ok`，coverage 1.0 |

这些是工程可复现结果，不是平台评分。正式对照应由平台按题面生成。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 通常能译出通顺段落，但难以保证 17 段不漏、术语全篇一致、数字单位不丢，
更难主动发现“把可能译成证明”。本 Skill 把这些问题变成逐段可复现的 QA 条目，并将
参考文献排除在翻译之外。差异在合成例上可复现，正式案例上的幅度未知，需平台白板
对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+；文本输入仅标准库，PDF 用 PyMuPDF/pypdf/poppler）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/mini_translations.json`、`examples/expected.md`
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/product-arena-01-5a9928c1
