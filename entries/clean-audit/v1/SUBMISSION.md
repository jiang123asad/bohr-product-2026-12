# SUBMISSION — 数据清洗与审计（challenge-a0e888fa）

作品：`data-cleaning-audit` Skill（2026-12 月度赛，data-analysis 赛道）。

## 好任务

真实实验表的脏法不是随机的：同一列混着 `-999` 与空白，`<LOD` 被当成 0，
`mg/L` 与 `µg/mL` 并排存在，同一 `sample_id` 出现两次但只有一行有终点值，
字典里的单位和表头单位互相矛盾。基础 Agent 最常见的处理是“看起来合理”地
补均值、删空行、把 `<LOD` 置零，最后得到一张干净但不可复核、且科学上可能
错误的数据表。

这个任务值得做，因为清洗结果会进入统计、作图和结论。一个可复核的清洗必须
同时满足：每个被改动的单元格都有原值、规则和来源；每个缺失值都保留其缺失
类型而不是被填成数字；每个被删的行都能说出是哪条规则删的；单位换算可逆；
报告里的数字能从结果表重算出来。Skill 把这些固化成产物，而不是只给一张
“已清洗”表。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare`
   - 读取真实 CSV/XLSX/SQLite/JSON，解析字典、表头单位和工单，写出 baseline
     `cleaned.csv`、`profile.json`、`cleaning_log.csv`、`before_after.csv`、
     `row_trace.csv`、`unresolved_items.csv`、`quality_report.md`、
     `cleaning_plan.json` 和 `work_order_template.json`。
2. 阅读 `quality_report.md`、`profile.json`、`work_order_template.json` 与
   `unresolved_items.csv`，把需要确认的列规则写入
   `/app/work/work_order.json`（字段、单位、物理范围、去重键、需要删除的行）。
3. `python scripts/run.py ... --stage finalize --work /app/work`
   - 合并工单，重新读取原始文件并应用规则，重写全部产物；`change_records` 记录版本。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核行守恒、去重、单位算术、日志覆盖、before_after 对 transform_map
     的覆盖、schema/contract 保留和“无静默插补”。
5. `python scripts/audit.py --result /app/output/result.json --out /app/output`
   - 从 CSV 重算全部计数，按 output_contract 逐字段检查 presence/type，写出
     `audit_report.json` 与 `contract_checklist.json`；未处理项写入
     `unresolved_items.csv`（分 blocking / review）。

### 关键设计

- **缺失类型学**：`empty`、`declared`、`sentinel`、`censored_lower`、
  `censored_upper`、`non_numeric` 分开记录；`0` 是数据，不是缺失。
- **不插补**：默认 `impute=false`。只有任务或工单明确要求时才执行；没有
  “均值填充”这种默认动作，请求未执行会进 unresolved。
- **字典优先、冲突留痕**：字典类型优先于推断类型；表头单位、字典单位和工作单
  单位三者不一致时保留原值并记录冲突，冲突解决前不做换算。
- **逐行可追溯**：`before_after.csv` 给出每个输入行、每个输出列的原值/改后值/
  是否改动/规则/kind/行状态（被删行也保留）；`row_trace.csv` 每行记录
  kept/dropped、删除原因、改动列与原/清洗后 SHA-256；`transform_map.csv`
  保留每个改动的可逆记录（含单位换算、单元格内单位、科学计数法、日期、去空格、
  乱码修复）。
- **去重分类与不擅自删除**：exact / near_key / key_duplicate / key_conflict；
  `key_conflict` 即使 `duplicate_action=drop` 也保留全部行，除非工单显式
  `drop_key_conflicts=true`；删除行必须有规则与理由。
- **可逆变换与精度**：单位换算记录因子/偏移，结果去除二进制浮点噪声；日期、
  文本、数值格式的规范化都写日志与计数。
- **物理边界与稳健检查分离**：字典/工单给出的边界触发标记；稳健 z 或 IQR
  只做 flag，按列汇总进 unresolved，不自动删值。
- **报告与结果一致**：`audit.py` 从 CSV 重算输入/输出/删除行、缺失、删失、
  重复、异常、越界、单位、日期、文本、trace 与未处理项计数，任何不一致都会
  失败；契约字段缺失或类型不符同样失败。
- **行守恒**：输入行 = 保留行 + 删除行，`row_trace` 每输入行一行，
  `validate.py` 与 `audit.py` 独立核对。

### 适用条件

适用于有原始表、最好有字典/工单/QC 规则的清洗、单位统一、去重、缺失分类和
schema 对齐。不适用于统计检验、建模、插补模型、因果推断或从标签猜数据。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 纯函数检查测试 `scripts/test_audit.py` | `PASS audit` |
| 合成输入 | 13 行，含 3 个重复组、1 个 key conflict、2 个 censored 值、1 次单位换算 |
| 静默插补 | 0 次；缺失/删失值原样保留并分类 |
| finalize 去重 | 删除 2 行普通重复（exact + near_key），保留 11 行；key conflict 两行均保留并标 blocking |
| 逐行追溯 | `before_after.csv` 104 个单元格行、`row_trace.csv` 13 行（含被删行） |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 独立审计 `audit.py` | `ok: true`，recount 全部通过，契约字段 10/10 ok |
| 未处理项 | 示例夹具 prepare 12 项（3 项 blocking，含未给方法的插补请求）；finalize 后 10 项（3 项 blocking）；task 明示不插补时少该项 |
| 空表/缺字典 | 返回 `empty`/`partial`，写明缺什么，不补造数据 |
| 重复运行 | 清洗结果和日志确定一致；输入目录内输出目录会被排除 |

这些数字只说明工程路径可跑通，不代表任何真实实验数据的清洗质量。
