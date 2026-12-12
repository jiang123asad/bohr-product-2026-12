# SUBMISSION — 多篇论文对比与综合（可比性优先）

作品：`multi-paper-comparison-matrix` Skill（`challenge-95061011`，Bohr Product 2026-12）。

## 好任务

“读几篇论文并综合一下”是高频但容易被做坏的任务。常见失败不是文字不流畅，而是：

- 把不同染料、不同材料、不同指标的数字放在一张表里直接平均；
- 矩阵单元格没有出处，读者无法回到原文核对；
- 把“本文发现”与“我认为”混在同一段，读者分不清哪些是原文结论；
- 只有一篇论文时，把单篇总结包装成“多篇综述”；
- 只报一致的结果，把冲突藏起来或取平均。

本任务值得做，是因为它要求的不是“写一段综述”，而是可核查的比较：每个格子有
`source_document_id`、`paragraph_id` 和逐字引用；先判断任务、指标、单位、材料、
污染物、预算是否可比，再决定能不能做定量综合；冲突必须保留；推断必须标注为推断。

## 好作品

### 用法

```bash
python /skills/weekly-skill/scripts/run.py --input /input --out /app/output --work /app/work --stage prepare
# 可选：根据 evidence-cards 修正 /app/work/matrix_overrides.json
python /skills/weekly-skill/scripts/run.py --input /input --out /app/output --work /app/work --stage finalize
python /skills/weekly-skill/scripts/validate.py --input /input --result /app/output/result.json
```

### 关键设计

- **精确出处**：文档 id 来自 workorder，绝不从标题猜；段落 id 优先保留原文
  `paragraph_id`，否则按阅读顺序 `P001...`；每格带 `quote`、`page`、`bbox`、
  `char_span`。`validate.py` 会重新检查 quote 是否真在所声明段落中逐字出现。
- **13 个默认字段**：question、population/material、material、method、sample
  size、task、metric、units、outcome、effect、limitations、pollutant、budget。
  workorder 可加字段，但默认字段始终保留，保证可比性维度齐全。
- **未报告 = null**：关键词没有命中就是 `unreported`，不填 0，不把“没提”当成
  “没有效果”。
- **可比性门槛**：对每一对文档比较 task、metric、units、material、pollutant、
  budget，状态为 `same/compatible/different/unknown`。核心维度不全相同/兼容，
  或污染物/预算不同，就判 `not_comparable`；不同染料、不同数据集绝不合并。
- **不做定量合并**：`pooling: not_attempted` 并写明原因（效应定义、基线、不确定度
  未统一）。即使存在可比组，也只报告“存在可比组”，不计算 pooled effect。
- **一致/冲突显式化**：按 metric 分组，方向来自 outcome/effect 引文；同向
  `agreement`，异向 `conflict`，只有一篇有方向 `single_document`。冲突保留并解释，
  不取平均、不选“赢家”。
- **来源发现与推断分离**：`source_findings` 只放有引文的格子；
  `synthesis_inferences` 每条 `inference: true`，带 `based_on`、confidence 和
  caveat，绝不混入来源发现。
- **单篇诚实**：只有一篇文档时 `status: partial`，summary 明说“单篇总结不构成
  多文献对比”，不生成跨文献一致/冲突结论。
- **覆盖与选择限制**：报告提供/解析/全文文档数、字段数、已报告格子、可比对数，
  并明说“只覆盖提供的文档，不是系统检索”。

### 适用条件

适用于有 comparison workorder 或明确多篇语料、需要共同字段矩阵与冲突梳理的综述
任务。不适用于需要风险偏倚评估、GRADE、统一效应量的正式 meta-analysis；本 Skill
不提供这些，也不会假装提供。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例与白板对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成语料 | 3 篇文档，13 个字段，26 个矩阵格 |
| D1/D2 | 同为活性炭吸附亚甲基蓝，核心维度可比 → `comparable: true` |
| D1/D3 | 任务（吸附 vs 光催化）、材料（活性炭 vs TiO2）、污染物（MB vs RhB）不同 → 不可比 |
| 可比对 | 3 对中 1 对可比，2 对不可比 |
| 冲突 | 检出 1 个方向冲突（removal efficiency 上升 vs 下降） |
| 定量合并 | `pooling: not_attempted`，未合并不同材料/染料 |
| 推断 | 所有 `synthesis_inferences` 均 `inference: true` 且有 `based_on` |
| 来源发现 | 全部有 quote + document + paragraph |
| 单篇分支 | `status: partial`，summary 明说单篇不构成多文献对比 |
| 空语料 | `status: empty`，不生成矩阵 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| `output_contract` | 原样保留，`matrix/comparability/agreements/conflicts/coverage` 可识别键填充 |
| 示例 mini workorder | 2 篇可比、方向冲突：2 文档、13 字段、26 格、20 格有引文、1 冲突、2 条推断，`ok` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 往往能写出一段连贯综述，但容易出现：格子无出处、把不可比数字平均、
把推断写成原文结论、单篇也写成“多篇一致”。本 Skill 把这些变成结构约束和校验：
quote 必须逐字命中、可比性逐对判定、冲突保留、推断单独标注、单篇强制 partial。
差异在合成例上可复现；正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_workorder.json`、`examples/expected.md`
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/challenge-95061011
