# SUBMISSION — 论证一致性与论点—证据链：让摘要、结果与结论说同一件事

作品：`cross-section-consistency-review`（challenge-16d4414d，Bohr Product 2026-12，Academic review 赛道）。

## 好任务

论证审查中最难自动化的部分，不是单句对错，而是**跨段一致性与论点—证据链**：摘要写 18%、
结果写 15%；结果只在一个站点、底土无显著变化，摘要却说“所有土壤”；结论写“proves /
universally”而结果只有一项单站点结果；讨论沿用摘要的 18%，但结果没有该值；摘要说
“显著”，结果却给出 p = 0.12；引言承诺检验的问题在结果中没有对应句。这些不是文字润色，
也不是统计复算，而是论证链条的断裂。

这个任务值得做，因为它要求把“结论过强”落成可核对的证据对：哪一段说了什么、哪一段与
之矛盾、数字差多少、哪一句结果可以支撑、哪些只是未找到候选证据。Skill 将摘要/引言/方法/
结果/讨论/结论分段，逐句盘点数字与措辞，建立 claim–evidence ledger，输出带双段 quote、
locator、severity 与具体 correction 的问题清单，并把“未找到/未匹配/未检查”与“确认问题”
分列，避免把不确定写成了缺陷。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 解析 manuscript 的 headings/sections/path，映射到 abstract/methods/results/discussion/conclusion；
     支持常见编号标题与中文标题；
   - 逐句建 claim inventory：numeric/universal/causal/certainty/hedged/recommendation、方向、
     百分比与其他数量、假设/转述标记；
   - 建 **claim–evidence ledger**：摘要/讨论/结论中的每条主张与结果（设计描述可到方法）中
     最相近的候选句配对，给 `supported / partially_supported / contradicted / not_found /
     unverified / assumption`、理由、匹配词与置信度；
   - 建 **aim coverage**：把引言的 aim/objective/test/hypothesis 句与结果/讨论对应；
   - 跨段检查：摘要/讨论/结论与结果的数字（百分比、百分点、p 值、OR/HR/RR/AUC 等）、
     同主题方向反转、显著性措辞与 p 值冲突、全称 vs 局限结果、确定性升级、无机制证据的
     因果措辞、未测量 outcome、methods vs results 样本量、缺段；
   - 每条 issue 给 type/severity/sections/全部 quotes/locator/finding/correction/confidence；
   - 输出 `review_gaps`（未确认的匹配缺口）与 `not_checked`（未做的外部核查），两者不混入
     issues；`status` 在有问题或 review gaps 时为 `partial`。
2. 阅读 `consistency_report.md`：先看 section map、checks、claim–evidence ledger、aim
   coverage、review gaps，再逐条核对 issue 的双段 quote、locator 与 correction。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立重解析 manuscript，验证每个
   quote 逐字且 section 对齐、每条 claim link 与 aim 的 locator 可回查、数字/方向/统计 cue
   与 issue 类型一致、severity 计数与 overall 可重算、百分比确实出现在原文、output_contract
   的每个键都已落地且别名值与目标一致。

### 关键设计

- **逐条论证有原文证据**：claim–evidence ledger 每条 link 都保留 claim 句与候选 evidence 句
  的逐字文本、双 locator、匹配词、共享 bigram、数值匹配与理由；没有候选时写 `not_found`，
  不补造句子。
- **未找到/不确定/异常单列**：`issues` 只放确认的跨段矛盾或过强表述；`review_gaps` 放
  `not_found`、`unverified`、`contradicted` 但尚未形成 issue 的 claim/aim 缺口；`not_checked`
  明列外部引文、原始数据/表格/图与缺失章节。三者分开计数，避免把“未找到”当“已证实”。
- **数字与统计不只覆盖百分比**：动态识别同一 kind + 局部 measure label 的百分比、百分点、
  p 值和常见 effect measure；同句“显著”与 `p > 0.10`、或摘要“显著”与匹配结果 `p > 0.10`
  触发 `statistical_inconsistency`。
- **方向与主题绑定**：`direction_mismatch` 只在共享主题、方向目标相容且没有接近的同向候选
  时触发，减少把“死亡率下降、步数上升”这类复合句误判为自相矛盾。
- **全称/确定性/因果分开**：abstract “all soils” + results “subsoil no change” →
  `scope_contradiction` high；conclusion “universally” → `overgeneralization` high；
  “proves” → `certainty_overclaim` high；discussion “drives” 无机制证据 → `causal_language`
  medium。
- **假设与转述守卫**：明确标注的 `if ... / hypothetical / 假设` 句、以及
  `previous studies show ...` 且无本研究线索的转述句，不作为作者过度推断或因果措辞报出。
- **样本量定位到句**：`sample_size_mismatch` 引用真正包含 `n`/样本单位的 methods 与
  results 句子；结果数与方法总数或某一臂一致时视为可解释，避免误报。
- **output_contract 自检**：原契约逐字保留；已知别名（`report`、`findings`、
  `claim_evidence` 等）在 `result.json` 中落地为真实键；`contract_compliance.checks`
  逐键记录 presence/type/non_empty/alias，未知键为 `null` 并列入 `unmapped`。
- **严重度可重算**：high 包含数字/方向/显著性冲突、范围矛盾、确定性升级、未测量 outcome；
  medium 包含政策外推、因果措辞、缺段、样本量不一致；overall 取最高。
- **只做稿件内部审查**：不查外部文献、不重算 p 值、不重算原始数据、不判断创新性；所有结论
  限定在 manuscript 自身段落，`not_checked` 如实声明边界。

### 适用条件

适用于“给定多段 manuscript + 需要检查摘要/结果/讨论/结论是否一致、每条主张是否有原文
证据、引言 aim 是否在结果交付”的学术审稿、编辑质检、论证审查。不适用于外部事实/引文
核查、原始数据重分析、因果推断验证、创新性评价或学术不端调查。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS`（原合成例、干净对照例、对抗回归例） |
| 原合成例 | 5/5 段；8 条 claim；10 issues（7 high、3 medium）；overall=high |
| 原合成例 claim links | 5 条：1 contradicted、4 not_found（含退化未测量相关）；未确认缺口与 issues 去重 |
| 干净对照例 `mini_clean_case.json` | 5/5 段、8 条 claim、0 issues、overall=none、status=ok、aim 1/1 addressed、0 review gaps |
| 干净对照例 claim links | 2 supported、3 partially_supported；无误报 issue |
| 对抗回归例（仅自测内） | 检出数字、方向、显著性、样本量、政策外推、全称过度推断；契约别名与 complete 自检通过 |
| 独立校验 `validate.py` | 两例均 `ok: true`，0 errors |
| 重复运行 | issue id/type/severity/locator 一致 |
| 空 manuscript | `status: empty` |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `report` 别名落地且等于 `issues`；`reviewer_notes` 保留并列入 `unmapped` |
| 契约自检 | `contract_compliance.checks` 5 项；`complete=true`、`all_non_empty=false`（未知键为 null） |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 常给“摘要与结果不一致，建议修改”的笼统判断；本 Skill 给出两段原文、两个
locator、具体差值（18% vs 15%）、claim–evidence 状态和改写建议。基础 Agent 也容易把
“结果说未测量”当成已回应，或把假设句/引用他人观点当作作者自己的结论；本 Skill 用
`assumption`/转述守卫与 `review_gaps` 分开处理。以上差异在合成例上可复现，正式案例上的
幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`、`scripts/argue.py`（Python 3.10+，仅标准库）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/mini_clean_case.json`、`examples/fixtures/`、
  `examples/expected.md`（均为合成）
- 复现命令：见 `README.md` 的 Quick start
- 版本：1.1.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。
