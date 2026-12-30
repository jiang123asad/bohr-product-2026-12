# 输出契约：S02 电池充放电/循环性能图

## 必需产物

| 文件 | 内容 |
|---|---|
| `figure.svg` | 双面板可编辑 SVG；含 `chg-<n>`、`dchg-<n>`、`cyclabel-<n>`、`retention`、`ce` 等 gid |
| `figure.png` | 300 dpi 预览，由最终 SVG 渲染（可选，默认生成） |
| `figure_info.json` | 列映射、单位、有效配置、逐圈指标、缺失圈/半圈、轴范围、gid 自检 |
| `issues.json` | 契约问题清单与单独的 `anomalies` 数组 |
| `anomalies.csv` | 单列异常台账：`category,severity,cycle,count,detail,action` |
| `output_contract_check.json` | `output_contract` 逐字段自检 |
| `result.json` | 统一结果契约 |
| `validation.json` | 仅运行 `validate.py` 时写出 |

## SVG 必填 gid

| 元素 | gid | 说明 |
|---|---|---|
| 第 n 圈充电曲线 | `chg-<n>` | 每个半圈一条 `Line2D`；n 来自 `cycles`/`plot_cycles` 且数据存在 |
| 第 n 圈放电曲线 | `dchg-<n>` | 同上；半圈缺失则不生成 |
| 第 n 圈圈号文字 | `cyclabel-<n>` | 右侧标注区文字对象，颜色对应曲线 |
| 第 n 圈引线 | `cyclead-<n>` | 可选；使用引线时设置 |
| 容量保持率数据点 | `retention` | 所有完整圈的有效点，落在右轴范围内 |
| 库仑效率数据点 | `ce` | 所有完整圈的有效点，落在右轴范围内 |

排版：`svg.fonttype='none'`、Arial 优先、普通文本 5–7 pt、线性坐标轴、清晰标注 `mAh g⁻¹`、`V`、`Cycle number`、`Coulombic efficiency`、`%`。

## result.json 最小字段

```json
{
  "case_id": "...",
  "challenge_id": "challenge-c855eb23",
  "skill_version": "1.1.0",
  "status": "ok | partial | empty | error",
  "summary": "一句话结果",
  "output_contract": {},
  "artifacts": [{"path": "figure.svg", "sha256": "...", "kind": "svg", "bytes": 0}],
  "sources": [{"path": "...", "sha256": "...", "kind": "csv", "status": "ok"}],
  "issues_summary": {"issues": 0, "flagged": 0, "anomalies": 0},
  "anomalies_summary": {"count": 0, "categories": [], "csv": "anomalies.csv"},
  "battery_metrics": {},
  "figure_info": {},
  "output_contract_check": {"ok": true, "present": true, "filled": [], "unmapped": []},
  "contract_fields": [],
  "uncertainty": [],
  "missing": [],
  "change_records": [],
  "validation": {"ok": true, "errors": [], "warnings": []}
}
```

## 状态语义

- `ok`：核心产物齐全，SVG/PNG/契约自检与独立校验通过。
- `partial`：核心产物存在，但契约字段未映射、gid/SVG 校验失败或 PNG 等降级；必须在 `uncertainty` 说明。
- `empty`：无输入行或无法解析任何数值行；不生成假图。
- `error`：CSV/配置不可读或缺必需列；尽量写 `result.json`。

## 契约自检

- `case.json` 的 `output_contract` 原样复制到 `result.json`。
- `output_contract_check.json` 为每个键记录 `status` 与 `target`：
  - `filled`：结果中已有同名字段；
  - `artifact`：映射到实际产物文件（如 `figure_svg` → `figure.svg`）；
  - `unmapped`：字段置 null 并列入 `unmapped`；`ok=false` 时 validation 记录错误。
- 支持嵌套 `required_fields`/`fields`/`properties`/`required`，保持原键名。
- `result.json` 的 `contract_compliance` 再次汇总 filled/unmapped。

## 异常单列

`issues.json` 同时含 `issues`（面向契约的问题）与 `anomalies`（原始数据/处理异常）；`anomalies.csv` 是同一异常台账的表格形式。常见类别：`missing_cycles`、`half_cycle_missing`、`rest_rows_excluded`、`step_inferred_from_current`、`missing_capacity_value`、`unparsed_rows`、`retention_base_missing`、`retention_unavailable`、`capacity_unit_degraded`、`negative_capacity`、`png_preview_unavailable`。

## 校验

`validate.py` 检查：result 必填字段、case_id、契约原样与自检报告、产物存在/非空/sha256、svg、png 宽度/非空白、`figure_info` 圈数/缺失圈/半圈/CE/保持率重算、SVG 文本标签、gid 完整唯一、字号范围（5–7 pt）与 `anomalies.csv` 表头。结构错误返回退出码 1。
