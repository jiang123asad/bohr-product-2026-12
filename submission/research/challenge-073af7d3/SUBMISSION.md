# SUBMISSION — 研究前沿与趋势：把“热点”限定在语料内

作品：`corpus-frontier-trend-analysis`（challenge-073af7d3，Bohr Product 2026-12，Deep research 赛道）。

## 好任务

“研究前沿”最容易变成不可复核的断言：看了十几篇文献就说某方向“正在爆发”，把语料内的
数量变化写成领域趋势，用高被引单篇代表整个主题，或者只给主题词云而没有任何时间、 venue、
方法维度的证据。评审无法判断结论来自语料还是来自模型先验。

这个任务值得做，因为趋势分析的价值不在“看起来热闹”，而在可复核的口径：主题如何定义、
每篇如何归类、时间如何分段、emerging/declining 的判定规则是什么、代表性工作按什么规则选、
结论的分母是什么。Skill 把这些口径全部显式化，并把每条 claim 限定在给定语料，标
`field_wide: false`；语料不足时降级为 `partial`，而不是补一个更大的结论。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 读取 papers；按显式 theme 或关键词打分（标题权重 2、摘要 1）归类；
   - 以语料年份中位数切成早期/晚期，计算主题 early/late 计数；
   - 输出 theme/year/venue/method 分布、emerging/declining/growing/stable 状态、
     最大方法迁移、每主题 earliest/latest/most-cited 代表；
   - 生成 corpus-scoped claims，每条带 metric、value、years、paper_ids、scope、
     confidence 与 basis。
2. 阅读 `trends.md`，核对语料规模、年份跨度、早期/晚期划分和每个主题的计数；所有 claim
   都以 “supplied corpus (N papers, YYYY-YYYY)” 开头的作用域。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立重算主题/年份/venue/method
   计数与状态，并拒绝 “the literature shows / globally / all studies / proves” 等越界措辞。

### 关键设计

- **分母明确**：所有 share 以给定语料为分母；`corpus.normalization` 明写
  “no field-wide denominator”；没有外部引文库或数据库计数。
- **主题可复算**：显式 theme 优先；否则关键词打分，平分按主题定义顺序；无命中 →
  `unclassified`，状态降为 `partial`。每篇只归一个主主题，`themes_all` 保留并列，
  计数不会重复。
- **时间规则透明**：`mid = lo + (hi-lo)//2`，早期 `[lo, mid]`、晚期 `[mid+1, hi]`；
  单年语料直接 `partial`，不硬造趋势。
- **状态是启发式**：early=0 & late>0 → emerging；late=0 或 late<0.5×early → declining；
  late>1.5×early → growing；其余 stable。文中明说不是显著性检验、不是因果。
- **代表性工作有规则**：每主题 earliest + latest + most cited（仅数值 citations）；
  同一篇可同时承担多个 criterion，合并标注；`selection_rule` 逐行保存，避免“只看高被引”。
- **空白限定语料**：declining 或 ≤1 篇的主题生成 `corpus_gap`，措辞固定为
  “gap in the supplied corpus, not evidence that the topic is absent from the field”。
- **输出可审计**：每个 claim 绑定 paper_ids 和 years；validator 重算全部计数，并检查
  越界措辞。

### 适用条件

适用于“有限论文语料 + 需要主题/年份/venue/方法分布、前沿信号、代表性工作、语料空白”的
趋势分析。不适用于实时文献计量、引文网络、领域全覆盖估计、未来预测或因果解释。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 语料 | 12 篇、2018–2025、8 个年份 |
| 主题 | soil-carbon 6（early 3 / late 3，stable）；machine-learning 4（0/4，emerging）；isotope 2（2/0，declining） |
| 年份表 | 8 行，总计 12；每年主题列之和等于 total |
| 方法迁移 | ml_model 0 → 4，delta +4（最大绝对迁移） |
| 代表工作 | 7 行：A 3、B 2（P5 同时 earliest+most cited）、C 2 |
| 语料空白 | isotope declining 生成 1 条 `corpus_gap` |
| 越界检查 | 0 条 `field_wide: true`；0 条缺少 “supplied corpus” scope |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | 主题计数、状态、claim id 完全一致 |
| 空输入 | `status: empty` |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `reviewer_notes` 保留并列入 `unmapped` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 倾向把语料内计数写成“领域正在爆发”，并用高被引单篇代表主题；本 Skill 每条
claim 带 corpus scope 和 `field_wide: false`，validator 直接拒绝 globally/all studies
一类措辞。基础 Agent 也常省略主题定义与时间切分，导致数字无法复算；本 Skill 把定义、
分段、状态规则和代表规则写进 `themes.json`/`trends.md`，validator 逐项重算。以上差异在
合成例上可复现，正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，仅标准库）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/expected.md`（合成）
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/research/challenge-073af7d3
