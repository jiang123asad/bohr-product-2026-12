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
类型而不是被填成数字；每个被删的行都能说出是哪条规则删的；单位换算可逆。
Skill 把这些固化成产物，而不是只给一张“已清洗”表。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare`
   - 读取真实 CSV/XLSX/SQLite/JSON，解析字典、表头单位和工单，写出 baseline
     `cleaned.csv`、`profile.json`、`cleaning_log.csv`、`quality_report.md`、
     `cleaning_plan.json` 和 `work_order_template.json`。
2. 阅读 `quality_report.md` 与 `work_order_template.json`，把需要确认的列规则写入
   `/app/work/work_order.json`（字段、单位、物理范围、去重键、需要删除的行）。
3. `python scripts/run.py ... --stage finalize --work /app/work`
   - 合并工单，重新读取原始文件并应用规则，重写全部产物；`change_records` 记录版本。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核行守恒、去重、单位算术、日志覆盖、schema/contract 保留和“无静默插补”。

### 关键设计

- **缺失类型学**：`empty`、`declared`、`sentinel`、`censored_lower`、
  `censored_upper`、`non_numeric` 分开记录；`0` 是数据，不是缺失。
- **不插补**：默认 `impute=false`。只有任务或工单明确要求时才执行，并记录
  方法、来源和影响范围；没有“均值填充”这种默认动作。
- **字典优先、冲突留痕**：字典的 `number`/`date`/`text` 类型优先于推断类型，
  数字形 ID 声明为文本时保留原文；表头/字典单位作为换算来源单位，工单目标单位
  不反向改写来源；表头单位、字典单位和工作单单位三者不一致时，保留原值并记录
  冲突；在冲突解决前不做换算。
- **去重分类**：exact / key / near / key_conflict。保留行、删除行、分组和理由
  全部写入 `duplicates.csv` 与 `dropped_rows.csv`，不静默丢行。
- **可逆变换**：每个单位换算写 `transform_map.csv`（原值、原单位、目标单位、
  因子/偏移、结果），可以反向复算；去空白、科学计数法/千分位和单元格内单位
  剥离也各写一条可逆记录，避免改动无留痕。
- **物理边界与稳健检查分离**：字典/工单给出的边界可以触发置缺失；稳健 z 或
  IQR 只做 `flag`，不自动删值。
- **行守恒**：输入行 = 保留行 + 删除行（或被标记为重复而保留的行），
  `validate.py` 独立核对。
- **重复运行**：表发现排除输出目录和输入 case 文件，避免下一次运行把上一次的
  `cleaned*.csv` 当成原始表。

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
| 合成输入 | 13 行，含 3 个重复组、1 个 key conflict、2 个 censored 值、1 次单位换算 |
| 静默插补 | 0 次；缺失/删失值原样保留并分类 |
| finalize 去重 | 删除 3 行重复，保留 10 行；`dropped_rows.csv` 有规则与理由 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 空表/缺字典 | 返回 `empty`/`partial`，写明缺什么，不补造数据 |
| 重复运行 | 清洗结果和日志确定一致 |

这些数字只说明工程路径可跑通，不代表任何真实实验数据的清洗质量。
