# SUBMISSION — 实验方案可行性评估（challenge-2e2c5820）

作品：`experiment-feasibility-review` Skill（2026-12 月度赛，experimental-design 赛道）。

## 好任务

一份方案在纸面上往往“技术上合理”，真正决定能不能开工的是另一组约束：设备型号
和排期、试剂货期、样本量、伦理审批、单日通量、预算、参数是否超出材料耐温。基础
Agent 常只评“方法是否合理”，把方案里没写的设备/价格/审批默认为已满足；审查意见
停在“建议进一步确认”，课题组拿到后还要重做一遍。

这个任务值得做，因为可行性结论必须能进入真实排期和采购。一个可复核的审查必须
同时满足：每条判断落在具体方案/合同行；没写的内容标 `unknown` 而不是 `pass`；
时间/成本/数量有算术；阻断项有解决动作和负责人；三个版本用同一把尺子比较；确认
缺口（gap）与开放问题（uncertainty）分开。Skill 把这些写进 `resource_status.csv`、
`blockers.csv`、`gaps.csv`、`uncertainty.csv` 和 `scorecard.csv`，而不是一段
“总体可行”的评语。

## 好作品

### 怎么用

1. `python -X utf8 -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 读取 3 个 candidate plans 与 prospective resource/price/booking contract；抽取
     设备/材料/样本/n/groups/replicates/时长/预算/参数/风险/伦理；匹配合同；换算
     数量单位；计算 shortfall、单日通量天数、样本总数、start/finish 与 known
     cost；按七类评分；写 `review.md`、`review.json`、`feasibility_matrix.csv`、
     `resource_status.csv`、`budget.csv`、`blockers.csv`、`scorecard.csv`、
     `risk_register.csv`、`gaps.csv`、`uncertainty.csv`、`contract_checklist.json`。
2. 读 `scorecard.csv` 和 `blockers.csv`：先解决 critical，再解决 major；不要因为
   麻烦把 `unknown` 改成 `pass`；`gaps.csv` 是已确认事实，`uncertainty.csv` 是待
   确认问题。
3. `python -X utf8 -B scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核 `output_contract` 字段类型/存在/空值及 `contract_checklist.json`；
     七类覆盖、加权分数、决策规则；finish/start drivers；单位换算、shortfall、
     通量天数、样本总数；cost 求和与预算；风险完整性；参数域；伦理状态；阻断项
     字段；CSV 行数、artifact 哈希和免责声明。

### 关键设计

- **七类检查项**：假设与变量、对照、设备材料、时间成本、参数范围、风险异常、
  伦理安全；每类 `pass|conditional|unknown|fail`，权重 15/15/15/15/10/15/15。
- **资源状态六分法**：`available|partial|outsourced|procure|missing|unknown`；
  合同里没有 → `unknown`，**不假设可用**；单位不匹配 → `partial` 且数量未核实；
  换算后不足 → `missing` 并给出 `shortfall_qty`。
- **数量与通量**：常见质量/体积/计数单位换算；`days_needed = ceil(required /
  capacity_per_day)`，超过计划时长 → `partial`；样本 `n` 为每组时按
  `n × groups × replicates` 计算总数，不再只看 n。
- **风险分级**：每条风险有 `severity` 与 `severity_source`（`stated` /
  `derived:keyword` / `not_stated`）、detection/mitigation/stop rule/fallback、
  completeness 与 missing_fields；只有 ≥3 条已处置风险（mitigation 加
  detection/stop/fallback）且无 critical 未缓解才 `pass`；完整记录需三项齐全，
  仅名称的风险 → `conditional`。
- **参数域**：支持有限值列表、min/max、`a-b`、`>=a` 和单位换算；越界 → `fail`，
  缺单位/域/值 → `conditional`/`unknown`。
- **否定感知**：对照和伦理文本识别 `no/without/not included/...`；明确写
  “无人体/动物/危险触发”按 no-trigger 记录，“无需伦理审批”映射为
  `not_required`。
- **时间算术**：`start = max(匹配资源的预约/采购/审批等待, 合同级等待, 伦理
  lead)`，`start_drivers` 记录每项；缺失资源不产生“晚到”时间，而是阻断。
- **成本算术**：只加已知单价 × 换算后数量（`day_rate` 按使用天数）；未知价格
  单列，`within_budget=unknown`，不编总价。
- **缺口/不确定分离**：确认缺口（合同无此物、数量不足、单位/规格不符、参数越界、
  预算/超期、风险缺项）进 `gaps.csv`；缺少数量/价格/时长/审批日期/兼容性验证
  进 `uncertainty.csv`。
- **output_contract 自检**：字段别名映射、类型检查、存在/空值检查，逐字段写入
  `contract_checklist.json` 与 `result.contract_selfcheck`；字段不符时
  `validate.py` 报错，不伪造值。
- **阻断项可执行**：severity、category、issue、resolution、owner、status、
  locator、basis；critical 包括伦理未批、样本/数量不足、设备缺失、参数越界、
  预算超支、critical 风险未缓解。
- **决策规则明确**：≥4 类 unknown → `insufficient_information`；有 critical →
  `not_feasible`；≥80 且无 conditional/unknown/fail 且无 critical → `feasible`；
  ≥50 → `conditionally_feasible`。
- **合同是 prospective**：价格/状态不是 vendor quote/booking/approval；审查不授权
  执行，报告首页写明。

### 适用条件

适用于 2–3 个版本方案对一张资源/价格/预约合同的 desk review、gap analysis、预算/
排期检查和版本推荐。不适用于实际采购/预约/伦理审批，或替代科学同行评审。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（两个合成 fixture + 无合同用例，仅用于工程验证，不是正式
案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS`（含核心、数量/风险、无合同三组） |
| 规则单测 `scripts/test_rules.py` | `TEST-RULES PASS`（48 项：单位、通量、样本、否定、参数域、风险、合同字段） |
| 三版本 | 3 个 plan，恰好 1 个 recommended |
| 核心 V2 | `feasible`，被推荐 |
| 核心 V1 | 缺阳性对照、伦理 pending、风险仅名称 → `conditionally_feasible` |
| 核心 V3 | LC-MS `missing`、n=120 > 80 samples（shortfall 40）、温度 90 超出 20–80 → `not_feasible`，4 个 critical blockers |
| 数量 fixture P1 | 2 L → 2000 mL > 500 mL（shortfall 1500）、60 > 50 samples（shortfall 10）、通量 60/20=3 天 > 2 天 → `not_feasible` |
| 数量 fixture P2 | 0.4 L → 400 mL ≤ 500 mL；30/20=2 天；`positive control is not included` → controls conditional；`conditionally_feasible`，推荐 |
| 数量 fixture P3 | 风险仅名称 → conditional；伦理 pending lead 10 天 → start=10、finish=12；`conditionally_feasible` |
| output_contract | 核心 5/5、数量 fixture 别名 9/9 全部 ok |
| 无合同/单 plan | `partial`，没有 plan 被标 `feasible` |
| 独立校验 `validate.py` | 两个 fixture 均 `ok: true`，0 errors |
| 文本型 plan | markdown 标题/表格/项目符号中的设备/材料/数量/风险可抽取并通过校验 |

这些数字只说明工程路径可跑通，不代表任何真实实验室的资源、报价或审批状态。
