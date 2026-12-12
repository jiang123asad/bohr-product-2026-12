# SUBMISSION — 实验方案可行性评估（challenge-2e2c5820）

作品：`experiment-feasibility-review` Skill（2026-12 月度赛，experimental-design 赛道）。

## 好任务

一份方案在纸面上往往“技术上合理”，真正决定能不能开工的是另一组约束：设备型号
和排期、试剂货期、样本量、伦理审批、单日通量、预算、参数是否超出材料耐温。基础
Agent 常只评“方法是否合理”，把方案里没写的设备/价格/审批默认为已满足；审查意见
停在“建议进一步确认”，课题组拿到后还要重做一遍。

这个任务值得做，因为可行性结论必须能进入真实排期和采购。一个可复核的审查必须
同时满足：每条判断落在具体方案/合同行；没写的内容标 `unknown` 而不是 `pass`；
时间/成本有算术；阻断项有解决动作和负责人；三个版本用同一把尺子比较。Skill 把
这些写进 `resource_status.csv`、`blockers.csv` 和 `scorecard.csv`，而不是一段
“总体可行”的评语。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 读取 3 个 candidate plans 与 prospective resource/price/booking contract；抽取
     设备/材料/样本/n/时长/参数/风险/伦理；匹配合同；计算 start/finish 与 known
     cost；按七类评分；写 `review.md`、`review.json`、`feasibility_matrix.csv`、
     `resource_status.csv`、`budget.csv`、`blockers.csv`、`scorecard.csv`。
2. 读 `scorecard.csv` 和 `blockers.csv`：先解决 critical，再解决 major；不要因为
   麻烦把 `unknown` 改成 `pass`。
3. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核七类覆盖、分数范围、唯一推荐、finish 算术、known cost 求和、
     unknown 资源处理和 prospective-contract 免责声明。

### 关键设计

- **七类检查项**：假设与变量、对照、设备材料、时间成本、参数范围、风险异常、
  伦理安全；每类 `pass|conditional|unknown|fail`，权重 15/15/15/15/10/15/15。
- **资源状态六分法**：`available|partial|outsourced|procure|missing|unknown`；
  合同里没有 → `unknown`，**不假设可用**；样本量不足 → `missing`；产能不足 →
  `partial`。
- **时间算术**：`start = max(审批/采购/预约/伦理 lead time)`；`finish = start +
  duration`；缺失资源不产生“晚到”时间，而是阻断。
- **成本算术**：只加已知单价 × 数量；未知价格单列，`within_budget=unknown`，
  不编总价。
- **阻断项可执行**：severity、category、issue、resolution、owner、status；critical
  包括伦理未批、样本不足、设备缺失、参数越界、预算超支。
- **决策规则明确**：≥4 类 unknown → `insufficient_information`；有 critical →
  `not_feasible`；≥80 且无 conditional → `feasible`；≥50 →
  `conditionally_feasible`。
- **合同是 prospective**：价格/状态不是 vendor quote/booking/approval；审查不授权
  执行，报告首页写明。

### 适用条件

适用于 2–3 个版本方案对一张资源/价格/预约合同的 desk review、gap analysis、预算/
排期检查和版本推荐。不适用于实际采购/预约/伦理审批，或替代科学同行评审。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成 plans/contract，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 三版本 | 3 个 plan，恰好 1 个 recommended |
| V2 | `feasible`，被推荐 |
| V1 | 缺阳性对照、伦理 pending → `conditionally_feasible` |
| V3 | LC-MS `missing`、n=120 > 80 samples、温度 90 超出 20–80 → `not_feasible`，有 critical blockers |
| 未知资源 | LC-MS 未被当作 available；样本不足被标 missing |
| 七类覆盖 | 每个 plan 7/7 category |
| 无合同/单 plan | `partial`，没有 plan 被标 `feasible` |
| 独立校验 `validate.py` | `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实实验室的资源、报价或审批状态。
