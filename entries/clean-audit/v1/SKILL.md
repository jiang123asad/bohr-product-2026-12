---
name: data-cleaning-audit
description: 按数据字典与工单清洗科研表格并保留可复核证据：逐列画像，区分 empty/declared/sentinel/censored/non_numeric，标记重复与冲突行，做可逆单位换算、日期与文本规范化、物理边界与稳健异常检查，输出 cleaned.csv、逐行前后对照 before_after.csv、row_trace.csv、清洗日志与计数、output_contract 自检清单和未处理项清单，不静默插补或删行。Use when a task provides raw CSV/XLSX/SQLite/JSON measurements, a data dictionary or work order, and asks for cleaning, harmonisation, QC, missing-value handling, duplicate resolution, unit conversion, schema reconciliation or an auditable cleaned dataset.
---

# 科研表格清洗与审计

先读 /input/case.json、task.md 及其引用的实际表格、字典、工单和 output_contract，按原问题、字段语义、量纲和 output_contract 制作验收清单；保留 case_id、全部契约键名、类型和枚举。只处理授权材料，以原件为准，不按文件名或领域标签猜内容。工作区为 /app/work，及早把已验证部分保存在 /app/output，明确未完成处。示例均为演练数据，不能用于正式答案。

1. 清点输入：读 /input/case.json、task.md、output_contract，打开实际 CSV/XLSX/SQLite/JSON 表和数据字典，记录文件路径、SHA-256、表名、行列数、列名、表头单位、缺失代码、物理范围与去重主键。把「缺失/重复/异常/单位/日期与文本」五类处理要求和契约字段逐项抄成验收清单；缺字典或缺工单要写明，不按标签补造。
2. 先做保守基线：运行 `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare`，读取真实表格并应用已给出的字典/工单，写出 cleaned.csv、profile.json、cleaning_log.csv、before_after.csv、row_trace.csv、unresolved_items.csv、quality_report.md、cleaning_plan.json 与 work_order_template.json。歧义列保持原值并标 to_confirm。
3. 审阅并下规则：读 quality_report.md、profile.json、work_order_template.json 与 unresolved_items.csv，只依据字典、SOP、仪器范围或任务原文决定列类型、目标单位、缺失代码、物理范围、去重键和是否删行。把确认后的规则写入 /app/work/work_order.json（global、columns、drop_rows、rename）；未确认的保持 flag，不要为了“干净”而填均值、删异常或合并冲突行。
4. 定稿重跑：运行 `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage finalize --work /app/work`。脚本重新读取原始文件、合并工单、重写全部产物与逐行前后对照；未识别的工单字段记入 unresolved_items.csv，不猜测生效。
5. 独立复核：运行 `python /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output` 和 `python /skills/weekly-skill/scripts/audit.py --result /app/output/result.json --out /app/output`，逐条处理 error/warning：行守恒、去重与主键冲突、单位算术、日志覆盖、before_after 对 transform_map 的覆盖、契约字段类型与重算计数必须一致。不能消除的写进 unresolved_items.csv，分「待人工确认」与「不确定」，不静默改写。
6. 交付核对：按 output_contract 写/核对 /app/output/result.json，保留 case_id、全部键名与类型、状态、来源、证据、不确定项和 change_records；重开 JSON 与 CSV，核对 counts 与各表行数一致、contract_checklist.json 全部 ok、artifacts 的路径、字节与 SHA-256 对得上。区别原文、转换、推论与未确认。

## 关键规则

- **缺失类型学**：`empty`、`declared`、`sentinel`、`censored_lower`、`censored_upper`、`non_numeric` 分开记录；真值 `0` 是数据，不是缺失；默认不插补，只有任务明确授权并写明方法与来源才允许。
- **字典优先、冲突留痕**：表头单位、字典单位与工单单位不一致时保留原值并记录，冲突解决前不换算；未知单位不猜因子。
- **单位可逆**：每次换算在 transform_map.csv 保留原值、原单位、目标单位、因子/偏移与结果；单元格内单位（如 `12 µg/L`）与科学计数法/千分位也在 before_after.csv 与日志中留痕。
- **去重分类**：exact / near_key / key_duplicate / key_conflict；`key_conflict` 即使 `duplicate_action=drop` 也保留全部行，除非工单显式 `drop_key_conflicts=true`；被删行写入 dropped_rows.csv 并保留在 before_after.csv、row_trace.csv 中。
- **边界与异常**：物理边界来自字典/工单/任务规则，越界只标记，按规则才置缺失；稳健 z/IQR 只做 flag，从不自动删值。
- **行守恒**：`input_rows = output_rows + dropped_rows`；每行在 row_trace.csv 有一行（kept/dropped + 原因 + 前后 SHA-256 + 改动列）。
- **报告一致**：recount 从 CSV 重算各项计数，contract_checklist 逐字段检查 presence/type，二者写入 audit_report.json 与 quality_report.md。

## 专项检查

逐列画像并应用字典/工单清洗，写出 cleaned.csv、before_after.csv、row_trace.csv、cleaning_log.csv、transform_map.csv 与计数；缺失、删失、日期、单位、文本规范化都留规则与行 id。 在工作区按 README 组织实际输入，运行 `python -B /skills/weekly-skill/scripts/run.py --input /app/.../case.json --out /app/output`，处理每条异常。

独立复核行守恒、去重主键与冲突、单位算术、日志覆盖、before_after 覆盖 transform_map、契约保留与无静默插补。 在工作区按 README 组织实际输入，运行 `python -B /skills/weekly-skill/scripts/validate.py --input /app/.../case.json --result /app/output/result.json --out /app/output`，处理每条 error 与 warning。

按 output_contract 逐字段检查 presence/type，并从各 CSV 重算 counts（缺失、删失、重复、异常、单位、日期、文本、未处理项），核对报告数字与结果表一致。 在工作区按 README 组织实际输入，运行 `python -B /skills/weekly-skill/scripts/audit.py --result /app/output/result.json --out /app/output`，处理每条失败项。

## 输出

| 文件 | 内容 |
|---|---|
| `cleaned.csv` / `cleaned__<table>.csv` | 保留行的清洗结果；含 `__record_id`、`__qc_flags`、`__source_row` |
| `before_after.csv` | 每个输入行的逐单元格前后对照：行 id、原列/改后列、原值、改后值、是否改动、规则、kind、行状态 |
| `row_trace.csv` | 每个输入行一行：kept/dropped、删除原因、qc 标记、改动列、原始与清洗后 SHA-256 |
| `profile.json` | 清洗前列画像：类型、缺失/删失、单位、范围、重复计数 |
| `schema_before.json` / `schema_after.json` | 列名、类型、单位与改名历史，无列静默消失 |
| `cleaning_log.csv` | 每个问题代码/列的计数、动作、规则、样例行 id；含缺失、日期、单位、文本、异常与边界 |
| `transform_map.csv` | 每个改动单元格的原值、结果、kind、inverse 与单位 |
| `censored_values.csv` | `<LOD`、`>ULOQ` 等删失值的界与单位 |
| `duplicates.csv` / `dropped_rows.csv` | 重复组（exact/near_key/key_duplicate/key_conflict）与被删行规则 |
| `unresolved_items.csv` | 未处理项与不确定项：kind、行 id、当前状态、待确认内容、是否 blocking |
| `contract_checklist.json` | output_contract 逐字段自检：期望类型、映射目标、present、实际类型、是否 ok |
| `audit_report.json` | contract 清单、recount 校验、unresolved 汇总与总体 ok |
| `quality_report.md` | 画像、动作、重复、契约清单、未处理项、重算校验与限制 |
| `cleaning_plan.json` / `work_order_template.json` | 实际应用规则与二次确认模板 |
| `result.json` | case_id、status、契约字段、counts、证据、不确定项、来源与 change_records |

## 失败处理

| 情况 | 动作 |
|---|---|
| 无表格 | `status: empty`，列出搜索路径，不补造数据 |
| 文件不可读/损坏 | 记录文件与异常，继续其他表，`partial` |
| 缺字典 | 按表头画像，类型/单位标 `to_confirm`，不假设单位 |
| 字典与表头单位冲突 | 保留原值，记录两处单位，冲突解决前不换算 |
| 未知或不兼容单位 | 不换算；不兼容值置空并进 unresolved（blocking） |
| 全列删失 | 保留列并标 `all_censored`，不插补 |
| 主键冲突 | 默认保留全部行并标 `key_conflict`（blocking）；仅显式 `drop_key_conflicts` 才删 |
| 无明确规则的删行 | 不删行；只有 `drop_rows` 或 `duplicate_action=drop` 才删，并逐行写原因 |
| 工单字段不认识 | 不生效，写入 unresolved_items.csv 与 uncertainty |
| 契约字段缺失/类型不符 | contract_checklist 标 fail，audit 退出非零，先修正再交付 |

## 限制

- 不判断两个冲突单位中哪个科学上正确，只记录冲突与证据。
- 稳健异常与物理越界是复核提示，不等于错误证明。
- 近似重复按规范化主键/文本阈值匹配，可能漏掉语义重复。
- 不做统计建模、插补模型或因果推断；清洗决定可复核，但不自动保证科学正确。

## 最小合成示例

`examples/mini_case.json` + `examples/mini_data.csv` 为 13 行合成演练数据，含重复组、主键冲突、删失值、`-999`、科学计数法、单元格内单位与单位换算。运行：

```bash
python scripts/run.py --input examples/mini_case.json --out /tmp/clean_out
python scripts/validate.py --input examples/mini_case.json --result /tmp/clean_out/result.json --out /tmp/clean_out
python scripts/audit.py --result /tmp/clean_out/result.json --out /tmp/clean_out
python scripts/selftest.py
python scripts/test_audit.py
```

预期（仅工程验证，不是科学结果）：13 输入行、3 重复组、1 主键冲突、2 删失值、1 单位换算、0 插补；finalize 删除 2 行普通重复、保留主键冲突两行，保留 11 行；契约字段全部 ok（示例 mini_case 为 10/10）。详见 `examples/expected.md`。
