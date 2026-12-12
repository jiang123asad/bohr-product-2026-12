# SUBMISSION — 论证前后一致性：让摘要、结果与结论说同一件事

作品：`cross-section-consistency-review`（challenge-16d4414d，Bohr Product 2026-12，Academic review 赛道）。

## 好任务

论证审查中最难自动化的部分，不是单句对错，而是**跨段一致性**：摘要写 18%、结果写 15%，
讨论继续沿用 18%；结果只在一个站点、底土无显著变化，摘要却说“所有土壤”；结论用
“proves / universally”而结果只有 p=0.03；结论推荐“应当推广到所有土壤”，但没有相应证据；
声称逆转土壤退化，结果段却写“未测量退化”。这些不是统计错误，也不是引用错误，而是论证
链条断裂。

这个任务值得做，因为它要求把“结论过强”落成可核对的证据对：哪一段说了什么、哪一段与之
矛盾、数字差多少、需要怎么改。Skill 将摘要/方法/结果/讨论/结论分段，逐句盘点数字、方向、
全称/因果/确定性措辞，输出带双段 quote、locator、severity 与具体 correction 的问题清单，
并明确只做内部一致性，不做外部事实核查或重分析。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 解析 manuscript 的 headings/sections/path，映射到 abstract/methods/results/discussion/conclusion；
   - 逐句建 claim inventory：numeric/universal/causal/certainty/hedged/recommendation、方向、百分比与 outcome；
   - 跨段检查：摘要 vs 结果数字、讨论 vs 结果数字、全称 vs 局限结果、结论全称/政策建议、
     确定性升级、无机制证据的因果措辞、未测量 outcome、methods vs results 样本量、缺段；
   - 每条 issue 给 type/severity/sections/全部 quotes/locator/finding/correction/confidence；
   - 输出 section map、4 项检查状态、overall severity。
2. 阅读 `consistency_report.md`：先看 section map 与 checks，再逐条核对双段 quote 与
   locator；确认 correction 是可执行的改写，而不是“建议加强论证”。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立重解析 manuscript，验证每个
   quote 逐字且 section 对齐、数字/全称/因果/确定性 cue 与 issue 类型一致、severity 计数与
   overall 可重算、百分比确实出现在原文。

### 关键设计

- **双段证据**：数字不一致类 issue 同时引用摘要与结果两段原文及 locator；scope contradiction
  同时引用全称句与局限结果句，避免只给结论不给对照。
- **数字按 outcome 配对**：只有同一 outcome 的百分比才比较；18% vs 15% 是 high
  `inconsistent_number`；讨论中无 metric 的 18% 与结果所有百分比比对，缺失则
  `number_not_in_results`。
- **全称/确定性/因果分开**：abstract “all soils” + results “subsoil no change” →
  `scope_contradiction` high；conclusion “universally” → `overgeneralization` high；
  “proves” → `certainty_overclaim` high；discussion “drives” 无机制证据 → `causal_language`
  medium。
- **未测量 outcome 单列**：即使结果段写 “degradation was not measured”，仍触发
  `unmeasured_outcome` high；不把“写了未测量”当成已回应。
- **政策建议与外推分开**：conclusion “should be applied to all soils” →
  `policy_overreach` medium，与全称断言分开计数。
- **严重度可重算**：high 包含数字不一致、方向/范围矛盾、确定性升级、未测量 outcome；
  medium 包含政策外推、因果措辞、缺段、样本量不一致；overall 取最高。
- **只做内部一致性**：不查外部文献、不重算统计、不判断创新性；所有结论限定在 manuscript
  自身段落。

### 适用条件

适用于“给定多段 manuscript + 需要检查摘要/结果/讨论/结论是否一致、是否存在过度推断与
数字矛盾”的学术审稿、编辑质检、论证审查。不适用于外部事实/引文核查、统计重分析、因果
推断验证、创新性评价或学术不端调查。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 段落 | 5/5 齐全；8 条 claim 纳入 inventory |
| C001 | 摘要 18% vs 结果 15%，`inconsistent_number` high |
| C002 | 讨论沿用 18%，结果无此值，`number_not_in_results` high |
| C003 | 摘要 “all soils” vs 底土 “no significant change”，`scope_contradiction` high |
| C004 | 结论 “universally”，`overgeneralization` high |
| C005 | 结论 “should be applied to all soils”，`policy_overreach` medium |
| C006 | 摘要 “proves”，`certainty_overclaim` high |
| C007/C008 | 讨论/结论 causal 措辞，无机制证据，`causal_language` medium ×2 |
| C009/C010 | 摘要/结论声称逆转退化，结果写未测量，`unmeasured_outcome` high ×2 |
| 总计 | 10 issues：7 high、3 medium；overall=high |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | issue id/type/severity/locator 完全一致 |
| 空 manuscript | `status: empty` |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `reviewer_notes` 保留并列入 `unmapped` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 常给“摘要与结果不一致，建议修改”的笼统判断；本 Skill 给出两段原文、两个
locator、具体差值（18% vs 15%）和改写建议。基础 Agent 也容易把“结果说未测量”当成已回应，
或把全称断言、因果措辞、政策建议混为一类；本 Skill 分成四类 issue，并按 high/medium 区分。
以上差异在合成例上可复现，正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，仅标准库）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/fixtures/manuscript.md`、`examples/expected.md`（合成）
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/review/challenge-16d4414d
