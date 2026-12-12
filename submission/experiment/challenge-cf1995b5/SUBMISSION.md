# SUBMISSION — 实验方案生成与优化（challenge-cf1995b5）

作品：`experiment-protocol-builder` Skill（2026-12 月度赛，experimental-design 赛道）。

## 好任务

研究目标写成“探究 X 对 Y 的影响”很容易，写成一份能排期、能执行、能被同行评审的
方案很难：假设要可检验，变量要有操作定义和单位，对照要能排除具体混杂，样本量要
有公式和输入，步骤要绑定设备/试剂/时长/依赖，参数要写量程和越界处置，风险要有
检测和止损，安全/伦理要标确认状态。基础 Agent 常给一份“准备样品—设置对照—检测
分析—统计”的通用目录，看起来完整，实验室却无法据此排期。

这个任务值得做，因为方案是实验的第一道质量关口。一个可复核的方案必须同时满足：
每个数字有来源或公式；每个对照说明排除了什么；每个缺失项明确标 `to_confirm`；
设备/试剂/价格/审批不被编造；并且给出可比较的版本。Skill 把这些写进
`assumptions.csv`、`sample_size.json` 和三个 versioned plans，而不是只写一段
“实验步骤”。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work`
   - 读取真实 case，生成 variables/controls/sample size/materials/equipment/steps/
     timeline/risks/safety/data management/assumptions，写 `protocol.md`、
     `protocol.json` 和三个 `candidate_plans/V*.md`。
2. 读 `assumptions.csv` 和 `protocol.md` 第 12 节，把需要修正的字段写入
   `/app/work/protocol_overrides.json`（与 case 同结构，深合并）。
3. `python scripts/run.py ... --stage finalize --work /app/work`
   - 重算三个版本并重写全部产物。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核样本量公式、DAG/关键路径、三版本、成本算术、缺失 catalogue/price、
     安全/伦理字段和 contract。

### 关键设计

- **公式化样本量**：两组均值 `2(z_{1-α/2}+z_power)²σ²/Δ²`；比例、标准化效应和
  有限总体校正分别处理；没有 effect size/SD/CV 时给 3×3 敏感性网格，不编一个 n。
- **对照有目的**：阴性/溶剂、阳性/参考、随机化/区组/盲法；每个对照写清排除哪类
  混杂，只有阴性对照不算完整。
- **事实/假设/待确认三分**：`assumptions.csv` 每行 `fact|assumption|to_confirm`，
  带来源和影响；`execution_ready` 始终为 false，直到确认项关闭。
- **不编 catalogue/price**：缺失 catalogue 写 `null`；缺失价格写 `null`，成本标
  `partial_unknown_prices`；不写“约 ¥X”。
- **依赖 DAG + 关键路径**：步骤 start/finish 由前驱最大完成时间计算；关键路径和
  总时长可复核；没有 duration 不假装可排期。
- **三版本**：V1 screening（更少 level/batch）、V2 confirmatory（full levels、
  2 batches）、V3 high-information（更高重复/batch）；比较 n、power、时长、已知成本
  和 run budget，推荐满足约束的最高信息版本（默认 V2）。
- **风险/止损**：污染、样本不足、仪器故障、无信号、揭盲/分配错误等，均有检测、
  缓解、stop rule 和转人工节点。
- **安全/伦理**：hazard/SDS/PPE/waste、人体/动物材料、审批状态/ID/知情同意；
  缺失审批是 blocking confirmation，不假设已批准。

### 适用条件

适用于有研究目标、设计/因素、资源约束和（最好）SOP/价格的方案生成、比较和细化。
不适用于实际执行、采购/预约、伦理审批代办，或把 planning scenario 当成真实
vendor quote/lab approval。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成 case，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 样本量 | effect 0.5、SD 1.0、α 0.05、power 0.8 → **63/组，126 总** |
| 三版本 | V1/V2/V3 生成，恰好 1 个 recommended |
| 缺失价格 | vehicle 价格缺失 → `cost_known=null`、`partial_unknown_prices`，未编价格 |
| 缺失 catalogue | 保留 `null`，未编 SKU |
| 时间线 | 6 步 DAG，关键路径可计算，总时长 1.49 working days |
| 安全/伦理 | hazard/SDS 与 approval 字段写入；`execution_ready=false` |
| 欠定义 case | `partial`，敏感性网格 + generic step template + 3 版本 |
| 独立校验 `validate.py` | `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实实验方案的可行性或安全性。
