# SUBMISSION — 系统性文献综述：可复核的筛选与证据表

作品：`snapshot-systematic-review`（challenge-51977f9b，Bohr Product 2026-12，Deep research 赛道）。

## 好任务

系统综述不是“检索一次 + 写一段总结”。真实流程要求：研究问题拆成可检索结构；纳排标准条款化；
每条记录在题录和全文两轮都有结论与排除理由；PRISMA 计数能对上；纳入研究有提取表和偏倚
风险评价；结论只从证据表里来，并说明冲突与空白。现有 Agent 常把纳排标准在筛选途中悄悄放宽，
排除理由缺失，质量评价只剩“质量较高”，综述论断找不到回链位置。

这个任务值得做，因为系统综述的价值在于可复现。一个可复核的快照综述必须让另一个人拿着同样
输入和记录，能重算出纳入集、排除理由和计数。Skill 把这些环节固化成协议、逐条记录和可核对
的表格，同时明确：输入是有限快照，不冒充实时检索，也不冒充双人筛选。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 解析 review_question、条款化 criteria、records 与 supplied search_log；
   - 按 DOI/标题+年份去重；题录筛选；全文筛选；每条给出 reason code + locator；
   - 对齐 PRISMA-like 三条等式；对纳入研究做提取表与六域偏倚风险；按 outcome 做方向
     vote count，明确“不是 meta-analysis”。
2. 阅读 `protocol.md`、`screening.csv`、`prisma_flow.json`；确认每条排除都有理由、
   `reconciliation` 三项均为 PASS、提取表/ RoB 表恰好覆盖纳入集。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立重算计数、覆盖、纳入条件、
   RoB 词表/locator 与 snapshot-only 标志。

### 关键设计

- **协议先行**：criteria 条款带 id、dimension、terms、min_year；`protocol.json` 记录
  阶段、来源与边界；search_log 每行标 `supplied: true`，不声称实时检索。
- **两阶段筛选**：先排除标准（E#），再逐条纳入标准（I#）；不满足即 `I#_not_met`；
  题录/摘要为空 → `maybe/insufficient_info`，不强行纳入。全文不可得 →
  `fulltext_not_available`，不静默纳入。
- **PRISMA 可对账**：`identified = duplicates + screened`；
  `screened = excluded_TA + fulltext_assessed`；
  `fulltext_assessed = excluded_FT + included`。`prisma_flow.json.reconciliation`
  保存重算值，`flow_reconciled` 只有三项全等才为 true。
- **偏倚风险有依据**：六个域（selection/performance/detection/attrition/reporting/other）
  各给 low/some_concerns/high/unclear + basis 原文 + locator；未报告写
  “Not reported in the supplied text.”，不把“没报告”写成“做错了”。meta-analysis
  明确标注未做 AMSTAR 式评价。
- **综合不越界**：只做方向 vote count，按 outcome 分组；claim 明说不是 pooled effect；
  `meta_analysis: false`；置信度只用 low/moderate，不用 high。
- **边界诚实**：`snapshot_only: true`、`live_search: false`、
  `dual_human_screening: false` 是结果字段和校验不变量；supplied label 标为 supplied，
  不冒充人工双筛。

### 适用条件

适用于“有限题录快照 + 明确纳排标准 + 需要筛选记录/PRISMA 计数/提取表/偏倚风险/ bounded
synthesis”的系统综述式任务。不适用于实时数据库检索、meta 分析/ pooled effect、GRADE
 certainty 或替代第二名人工作者。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 记录覆盖 | 10/10 条各一行筛选记录 |
| 去重 | R009 与 R001 同 DOI → duplicates_removed=1 |
| PRISMA 计数 | identified 10 = 1 + 9；screened 9 = 4 + 5；fulltext 5 = 1 + 4 |
| 题录排除 | R003 incubation(E1)、R005 review(E2)、R006 leaching(E3)、R008 pre-2018(I5_not_met) |
| 全文排除 | R007 fulltext_not_available |
| 纳入集 | R001、R002、R004、R010 |
| 提取/ RoB | 各 4 行，恰好覆盖纳入集；6 域齐全 |
| 综合 | 2 increase、1 mixed、1 no_effect 的 vote count；`meta_analysis: false` |
| 边界字段 | `live_search=false`、`dual_human_screening=false`、`snapshot_only=true` |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | 筛选决策与理由完全一致 |
| 空输入 | `status: empty` |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `reviewer_notes` 保留并列入 `unmapped` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 容易在筛选途中放宽标准、用“相关性”替代条款判定，并且不做 PRISMA 对账；本
Skill 每条记录绑定 criterion id 和 locator，三项等式不成立就标 `partial`。基础 Agent 也
常把“未报告”写成“高偏倚风险”，或把 vote count 写成 meta 结论；本 Skill 分开记录
`unclear` 与真实缺陷，并明确 `meta_analysis: false`。以上差异在合成例上可复现，正式案例上
的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，仅标准库）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/expected.md`（合成）
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/research/challenge-51977f9b
