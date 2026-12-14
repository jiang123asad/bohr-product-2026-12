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

1. `python -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work`
   - 读取真实 case，生成 variables/controls/sample size/materials/equipment/steps/
     timeline/risks/safety/data management/assumptions，写 `protocol.md`、
     `protocol.json` 和三个 `candidate_plans/V*.md`；另写假设—证据链、测量反馈、
     修订证据与结构化预检产物。
2. 读 `assumptions.csv`、`preflight.json` 和 `protocol.md` 第 12–15 节，把需要修正的
   字段与 `_revision={reason,evidence,conclusion_scope}` 写入
   `/app/work/protocol_overrides.json`（与 case 同结构，深合并；列表替换）。测量反馈
   使用扁平或 `parameters`/`targets` 嵌套记录，逐行检查参数/目标完整性、单位、有限域和 QC。
3. `python -B scripts/run.py ... --stage finalize --work /app/work`
   - 重算三个版本并重写全部产物；`revision_log.json`、`effective_case.json` 与
     `result.change_records` 保留精确 diff、理由、证据和结论范围影响。
4. 若存在 Opentrons 自动化，明确 labware/deck/pipette/source/destination/volume 等步骤参数，
   运行 `python -B scripts/opentrons_simulate.py --protocol ... --out /app/work/opentrons_simulation.json
   --runlog /app/work/opentrons_runlog.txt`；只离线模拟，不连接硬件，不伪造 pass。
5. `python -B scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核样本量公式、DAG/关键路径、三版本、成本算术、缺失 catalogue/price、
     安全/伦理字段和 contract，并重新计算链条链接、测量接收、输入哈希、修订 diff 和预检语义。

### 关键设计

- **公式化样本量**：两组均值 `2(z_{1-α/2}+z_power)²σ²/Δ²`；比例、标准化效应和
  有限总体校正分别处理；没有 effect size/SD/CV 时给 3×3 敏感性网格，不编一个 n。
- **对照有目的**：阴性/溶剂、阳性/参考、随机化/区组/盲法；每个对照写清排除哪类
  混杂，只有阴性对照不算完整。
- **事实/假设/待确认三分**：`assumptions.csv` 每行 `fact|assumption|to_confirm`，
  带来源和影响；`execution_ready` 始终为 false，直到确认项关闭。
- **不编 catalogue/price**：缺失 catalogue 写 `null`；缺失价格、数量或混合币种使总成本标
  `partial_unknown_resource_inputs`，已知 subtotal 单独展示；不写“约 ¥X”。
- **严格数值与单位**：alpha/power/tails、效应量、比例和资源数量只接受有限数值标量；
  嵌入单位、NaN/Inf、残缺方法输入返回 `input_error`。`mM/mmol/L` 与 `mm`、
  `µM` 与 `µm` 不混用。
- **依赖 DAG + 每样本工作量**：步骤 start/finish 由前驱最大完成时间计算；`per_sample`
  步骤按候选 `total_n` 放大工作量，关键路径按执行顺序输出。未知样本量、环、负时长或
  单位不兼容时不生成虚假排期；多批次和共享资源日历仍是待确认约束。
- **三版本**：V1 screening（单批次）、V2 confirmatory（两个独立批次）、
  V3 high-information（1.5× n/group/batch、三个独立批次）；均保留输入声明的主要 arms，
  比较 n、power、依赖排期、成本/币种和资源可得性。只有算术约束全部支持时才按信息量推荐，
  否则明确标为 V2 fallback，不把未知可行性写成通过。
- **风险/止损**：污染、样本不足、仪器故障、无信号、揭盲/分配错误等，均有检测、
  缓解、stop rule 和 alternative path；未评估的 likelihood/impact 保持待确认。
- **安全/伦理**：hazard/SDS/PPE/waste、人体/动物材料、审批状态/ID/知情同意；
  缺失审批是 blocking confirmation，不假设已批准。
- **假设—证据链与判定**：`design_ledger.json` 明确连接假设→变量→对照→样本→步骤→
  判定→风险；主比较、统计/效应/QC 门和无效run语义分开，非显著不等于等效，对照失败
  不等于阴性生物学结论。
- **参数/目标/约束反馈闭环**：借鉴 BayBE 的边界，逐行验证真实测量后才允许作为修订
  证据；只有显式 `qc_pass=true` 且完整的执行记录可被接收。非有限值、单位不兼容、越域、
  pending/planned、QC失败或未确认记录被隔离，不隐式拟合模型或编造下一轮推荐。
- **修订证据**：原输入/有效输入/override 哈希、JSON Pointer before/after、理由、证据、
  计划指标和结论范围完整留痕；测量变更必须逐行连接证据，显式 review request 必须有
  changed-path 响应或合理的不变更处置。缺项会被独立校验拒绝。
- **结构化预检与模拟**：结构错误和执行待确认项分开；重复ID、未知依赖、环、缺失参数/
  时长、测量错误和自动化证据逐项可见。可选 Opentrons 适配器保存 runlog 与哈希，离线
  模拟不代表校准、安全审批或实际执行。方法来源链接见 `references/method.md` 第 12–15 节。

### 适用条件

适用于有研究目标、设计/因素、资源约束和（最好）SOP/价格的方案生成、比较和细化。
不适用于实际执行、采购/预约、伦理审批代办，或把 planning scenario 当成真实
vendor quote/lab approval。

## 好效果

平台当前最佳公开显示分为 **81.6667**（attempt `159848`，2026-12-14 快照；作者排名 4/47）。
此前一次提交失败，随后两次为 80.6667、81.6667；1.2.0 是本轮后续本地增强，尚未平台复评。
自动评分不等同于逐例人工评审或相对基础 Agent 的白板增益。

已实际完成的本地验证（合成 case，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | 65 项通过，`SELF-TEST PASS` |
| 决赛边界回归 `scripts/finalist_regression.py` | 49 项通过，覆盖严格数值、单位、每样本排期、QC/反馈和 contract |
| 样本量 | effect 0.5、SD 1.0、α 0.05、power 0.8 → **63/组，126 总** |
| 三版本 | V1/V2/V3 生成，恰好 1 个 recommended |
| 缺失价格 | vehicle 价格缺失 → `cost_known=null`、`partial_unknown_resource_inputs`，未编价格 |
| 缺失 catalogue | 保留 `null`，未编 SKU |
| 时间线 | 6 步 DAG，126 个样本的每样本工作量纳入排期，总时长 **17.12 working days**；关键路径为 S01→S06，非共享资源/日历承诺 |
| 安全/伦理 | hazard/SDS 与 approval 字段写入；`execution_ready=false` |
| 欠定义 case | `partial`，敏感性网格 + generic step template + 3 版本 |
| 假设—证据链与预检 | 链接完整；判定/QC门明确；结构预检通过且待确认项保留 |
| 测量驱动 finalize | 1 条完整、同单位、域内、QC通过合成记录被接收；不生成虚假优化推荐 |
| 修订证据 | budget/measurements 2 个精确 diff；理由、证据、结论范围、原生 change records 齐全 |
| 负例：修订无证据 | `evidence_complete=false`，独立校验按预期非零退出 |
| 负例：结构/测量 | 重复ID与环被检出；单位错误、越域、QC失败记录被拒绝；负例校验按预期失败 |
| Opentrons 缺失协议反例 | 返回码 2，写 `status=error`、`hardware_execution=false`；未声称模拟通过 |
| Opentrons 依赖缺失反例 | 当前环境未安装 `opentrons`；返回码 3，写 `status=unavailable`、`hardware_execution=false`，未做真实协议模拟 |
| 独立校验 `validate.py` | 正向 prepare/finalize 均 `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实实验方案的可行性或安全性。
