# SUBMISSION — 文献抽取数据清洗与标准化

作品：`literature-data-cleaner` Skill（`challenge-f4bca185`，Bohr Product 2026-12）。

## 好任务

文献数据清洗的失败通常不是“脚本没跑通”，而是：

- 列名各篇不同，靠人记；字段被静默丢弃；
- 单位换算只写结果，不写公式、不保留原值，复合单位/前缀/区间出错；
- 缺失被填 0 或均值，区间被取中点，`<LOD` 被当成 LOD；
- 把同一物质的不同写法、同一指标的不同条件、不同来源的重复值直接合并；
- 出现冲突时用一次换算“抹平”，而不是把冲突交给人判断；
- 改动无法沿规则回到输入行和原文。

本任务值得做，因为清洗后的表通常直接进入统计/绘图。一个可复核的清洗结果必须同时
给出：原值、规范值、换算公式与因子、字段字典、逐行变更记录、异常/待确认清单，并且
明确“抽取记录不是原始实验数据、不同条件/来源不可错并”。

## 好作品

### 用法

```bash
python /skills/weekly-skill/scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python /skills/weekly-skill/scripts/validate.py --input /input --result /app/output/result.json
```

### 关键设计

- **字段映射**：表头规范化 + 同义词表（source/paper/doi、compound/material、
  metric/parameter、value/result、unit/uom 等）；`case.column_map` 可覆盖；未映射列
  保留为 `extra.*` 并列 issue，不静默丢弃。
- **数值解析**：小数逗号 `1,23`、千分位 `1,200`、区间 `10-20`、`<5`/`>5`、`±`、
  科学计数法、`NA`/`-`/`nd` 等缺失码；区间保留 low/high，缺失保留 null，`<LOD`
  保留上界，不做任何插补。
- **单位换算**：长度/质量/时间/体积/质量浓度/摩尔浓度/比表面积/压力/能量/频率/
  百分比/温度；保留 `value_raw`/`unit_raw`，写 `factor`、`formula`、
  `conversion_status`。`M` vs `m`、`mM` vs `mm` 大小写敏感；`m/mm/um/nm` 在
  molar/浓度/metric 语境下按摩尔处理并写明。
- **未知单位**：不猜、不换算；原值保留，`unknown_unit` + `needs_review`，明确
  “不可跨单位比较”。
- **重复与冲突**：区分 `duplicate_exact`（同源/同材料/同指标/同条件/同原值/同位置）、
  `duplicate_key`（同键同规范值）、`key_conflict`（同键不同值）。默认不删除、不合并；
  不同来源/不同条件永不合并；同一物质拼写只按显式 synonym 归一。
- **异常**：配置 `valid_ranges` 与 IQR（>=4 个值）只打 flag，不改值、不删行。
- **可追溯**：每个改动写规则号（S-001/U-001/...）、row_id、before/after、reason、
  source；`schema.json` 记录字段类型、null 计数、`imputed_count: 0`。
- **状态诚实**：未知单位/关键冲突/警告 → `partial`，但清洗表仍完整；只有 info 级
  flag 才 `ok`。

### 适用条件

适用于长表格式（一行一个 measurement，含 value/unit）的文献抽取记录。不适用于宽表
自动 melt、模糊实体消歧、原始实验数据重建，或用换算替代科学冲突裁决。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例与白板对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成脏表 | 12 行，含同义词、NA、`<5`、`10-20`、`1,23`、`500 µg/mL`、`0.5 g/L`、未知单位、精确重复、重复键、键冲突、越界值 |
| 单位换算 | `500 µg/mL` → 500 mg/L；`0.5 g/L` → 500 mg/L（factor 1000，公式记录） |
| 缺失 | `NA` → `value=null`，`missing_value`，无插补 |
| 删失 | `<5` → `value=null`，`value_upper=5`，无替换 |
| 区间 | `10-20` → low=10/high=20，无中点 |
| 未知单位 | `furlong` → `unknown_unit`，`needs_review=true` |
| 重复 | 1 个精确重复、1 个重复键、1 个键冲突，均保留 |
| 越界 | 120% 超出 [0,100]，`out_of_range`，值不变 |
| `imputed_count` | 0 |
| 状态 | `partial`（未知单位 + 键冲突），清洗表仍完整 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| `output_contract` | 原样保留，`cleaned/schema/cleaning_log/issues` 可识别键填充 |
| 示例 mini case | 8 行，2 处变更，3 个重复/冲突标记，1 个未知单位，partial，0 errors |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 通常能写一段 pandas 清洗脚本，但容易：未映射列直接丢、单位换算无公式、
缺失填 0、区间取中点、把同指标不同条件合并、冲突用平均值抹平。本 Skill 把“原值保留、
换算公式、规则编号、重复/冲突不合并、未知单位不猜、imputed=0”变成结构约束和校验。
差异在合成例上可复现；正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，标准库）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/mini_extraction.csv`、`examples/expected.md`
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/challenge-f4bca185
