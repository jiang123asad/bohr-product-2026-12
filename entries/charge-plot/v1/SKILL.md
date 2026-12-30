---
name: battery-cycling-figure
description: "S02 电池充放电/循环性能图：从电池测试 CSV 与 JSON 配置生成可编辑 SVG/PNG、比容量、库仑效率、容量保持率、异常清单与 output_contract 自检；支持单/双容量列、CC+CV 拼接、缺失圈/半圈。"
version: 1.1.0
license: MIT
tags:
  - scientific-figures
  - electrochemistry
  - battery-cycling
  - reproducibility
triggers:
  - 需要从电池测试 CSV 生成电压-容量曲线与循环性能图，核对单位、循环数、保持率和库仑效率。
  - 需要按统一 gid 契约输出可编辑 SVG，并记录缺失圈、半圈和单位换算。
  - 科研图稿批量生产与可复现基线。
inputs:
  - 数据.csv（UTF-8 长表）
  - 要求.json（活性物质量、目标循环、保持率基准、容量类型、CE 定义、图宽）
  - case.json（可选，平台统一封装）
outputs:
  - figure.svg
  - figure.png
  - result.json
  - figure_info.json
  - issues.json
  - anomalies.csv
  - output_contract_check.json
---

# S02 电池充放电/循环性能图

## 何时使用

有一份电池/半电池测试长表（CSV）和一份作图配置 JSON，需要稳定地生成：

- 指定圈的电压-比容量充放电曲线（charge 实线、discharge 虚线，同圈 CC+CV 拼接为一条连续曲线）；
- 容量（或比容量）-循环曲线、库仑效率与容量保持率点；
- 可编辑文本的 `figure.svg`、300 dpi `figure.png`；
- 可复核的 `figure_info.json`、`issues.json`、`anomalies.csv`、`result.json` 与 `output_contract_check.json`。

不处理：多温度/多倍率自动分组、逐点增量容量、私有二进制测试仪格式、电化学模型拟合。

## 入口与调用

正式评测入口（包根目录与 `scripts/` 各有一份可直接运行的包装）：

```bash
python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>
python -X utf8 scripts/plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

兼容旧版 `case.json`：

```bash
python -X utf8 scripts/run.py --input case.json --out <输出目录>
```

`plot_cycles.py` 只依赖标准库、`matplotlib`、`numpy`；PNG 预览优先用 PyMuPDF，缺失时仍保留 SVG 并在 `uncertainty` 说明。单案例在 120 秒内完成；无外网访问。

## 输入

### 要求 JSON（评测字段）

```json
{
  "active_mass": 3.27,
  "active_mass_unit": "mg",
  "cycles": [1, 2, 5, 10, 50, 100],
  "retention_base_cycle": 1,
  "retention_of": "discharge",
  "coulombic_efficiency": "discharge/charge",
  "width_cm": 8.3
}
```

| 字段 | 规则 |
|---|---|
| `active_mass` / `active_mass_unit` | `mg` 或 `g`；转换为 mg 后按 g 计算比容量 `mAh g⁻¹ = 容量(mAh) / 质量(g)`。 |
| `cycles` | 要绘制充放电曲线的圈号；不存在的圈跳过且不残留 `cyclabel`。也是保持率 targets 的默认列表。 |
| `retention_base_cycle` | 保持率 100% 基准圈；也可为 `"first"`。基准圈缺失/半圈不完整时全部保持率为 null。 |
| `retention_of` | `"discharge"` 或 `"charge"`；决定容量曲线与保持率使用的半圈。 |
| `coulombic_efficiency` | `"discharge/charge"` 或 `"charge/discharge"`，按配置计算，不自动改口径。 |
| `width_cm` | 成图宽度，支持 `8.3` 与 `17.1` cm（按 mm = cm×10 传给 matplotlib）。 |

旧版字段仍兼容：`active_mass_mg`、`capacity_type`、`target_cycles`、`plot_cycles`、`figure_width_mm`、`mass_unit`。若同时给出，`retention_of` 优先于 `capacity_type`，`figure_width_mm` 优先于 `width_cm`。

### 测试记录 CSV（列序不限）

- **圈号列**：`Cycle ID`、`Cycle_Index`、`cycle number`、`Cycle`、`循环号` 等。
- **工步列**：`Step Type`、`工步状态`、`Step` 等；值如 `CC_Chg`、`CV_Chg`、`CC_DChg`、`Charge`、`Discharge`、`Rest`、`恒流充电`、`恒流放电`、`静置`。先判 Rest，再判 Discharge，最后判 Charge（避免 `discharge` 中的 `charge` 误判）。
- **无工步列**：按电流符号判别，放电为负、充电为正、静置为 0（可用 `current_sign` 反转）；电流为 0 的行严格剔除，不作为放电。
- **电压列**：`V` 原值，`mV` 自动除以 1000。
- **容量列**：单位写在列名中，兼容 `(mAh)`、`/mAh`、`[Ah]`、`/mA.h`、`(mAh/g)`、`mAh g⁻¹`；支持单个容量列（每工步归零）或 `Charge Capacity` + `Discharge Capacity` 双列（每圈归零累计）。负容量按绝对值处理并登记异常。
- **无活性质量且非比容量列**：降级为 `mAh`，在 `uncertainty` 明示，不臆造质量。

## 计算规则

1. **容量归一化**：每个半圈的容量换算到 mAh，再按 `capacity_plot = mAh / active_mass_g`（或直接使用表头 `mAh/g`）。每圈取该半圈曲线的最大比容量作为 `charge` / `discharge` 容量。
2. **CC+CV 拼接**：同一圈同一半圈内按工步分段；若后一段起始容量低于上一段终点，则按“每工步归零”加上偏移；统一平移到从 0 比容量起。若仪器输出的是剩余容量（从满容量递减到 0），自动镜像为递增曲线。最后按容量升序连线。
3. **库仑效率**：仅当同一圈充电、放电容量均有效且 > 0 时计算 `Q_dis/Q_ch×100` 或 `Q_ch/Q_dis×100`；半圈缺失时 CE 为 null，不画点、不用原始 CE 列补齐。
4. **容量保持率**：仅对“充放电半圈都完整”的圈计算 `Q(target)/Q(base)×100`；基准圈、目标圈缺失或半圈不完整时为 null，不插值、不补点。
5. **循环号**：按数据中实际出现的圈统计 `cycles_present`；`cycle_min..cycle_max` 间的缺口列入 `missing_cycles`；不完整圈列入 `missing_half_cycles`。
6. **轴范围与刻度**：
   - 均为线性坐标；所有有效数据点落在轴范围内。
   - 面板 (a)：x 从 0（或最小负值）到 `max×1.22`，右侧留出圈号标注区；y 上下各留 10% 余量，刻度用 `MaxNLocator`。
   - 面板 (b)：x 为 `cycle_min-0.5 .. cycle_max+0.5`（非负），右轴 `0 .. max(110, 数据最大值×1.10)`；容量轴 `0 .. max×1.15`，刻度整数/20 间隔。
7. **图例与标注**：面板 (a) 图例区分 Charge 实线/Discharge 虚线；每条选中曲线在右侧空白区直接标圈号，并可用 `cyclead-<n>` 引线避免压线；面板 (b) 图例含 Capacity、Coulombic efficiency、Capacity retention，并在末尾可计算的 target 处标注保持率。
8. **gid 契约**（SVG 可编辑文本，`svg.fonttype='none'`，Arial 优先，正文 5–7 pt）：

| 元素 | gid |
|---|---|
| 第 n 圈充电曲线 | `chg-<n>` |
| 第 n 圈放电曲线 | `dchg-<n>` |
| 第 n 圈圈号文字 | `cyclabel-<n>` |
| 第 n 圈引线（如绘制） | `cyclead-<n>` |
| 容量保持率数据点 | `retention` |
| 库仑效率数据点 | `ce` |

不存在的圈不生成 `chg/dchg/cyclabel`；不完整圈不进入 `ce` 或 `retention` 序列。

## 输出

| 文件 | 内容 |
|---|---|
| `figure.svg` | 双面板图，保留 `<text>`，含所有 gid |
| `figure.png` | 由最终 SVG 以 300 dpi 渲染的预览（可选但默认生成） |
| `figure_info.json` | 列映射、单位、活性质量、每圈指标、缺失圈/半圈、配置回显、轴范围、gid 校验 |
| `issues.json` | 面向契约的问题清单 + 单独列出的 `anomalies` 数组 |
| `anomalies.csv` | `category,severity,cycle,count,detail,action` 逐条异常 |
| `output_contract_check.json` | 对 `case.json` 中 `output_contract` 的逐字段自检 |
| `result.json` | 统一结果契约（字段、产物 sha256、validation、contract_compliance） |
| `validation.json` | 仅运行 `validate.py` 时写出的独立校验报告 |

## 异常处理（单列）

所有异常汇总到 `issues.json` 的 `anomalies` 与 `anomalies.csv`，并在 `figure_info.json` 的 `anomaly_categories` 回显；不静默吞掉：

| 异常 | 行为 |
|---|---|
| `missing_cycles` | 断线留空，不插值 |
| `half_cycle_missing` | 不画 CE / 保持率点 |
| `rest_rows_excluded` | 静置行剔除 |
| `step_inferred_from_current` | 电流符号推断，记录规则 |
| `missing_capacity_value` / `unparsed_rows` | 跳行并计数，不补数 |
| `retention_base_missing` / `retention_unavailable` | 保持率写 null 并说明 |
| `capacity_unit_degraded` | 无质量时只画 mAh，并写入 uncertainty |
| `negative_capacity` | 取绝对值并登记 |
| `png_preview_unavailable` | 保留 SVG，状态与 uncertainty 说明 |

## 合成示例与复现

`examples/synthetic_official.csv` + `examples/config_official.json` 是合成数据（不是正式答案）：6 圈、缺第 4 圈、第 5 圈只有充电、双容量列、mV 电压、Rest 行；2 mg 活性物质、8.3 cm 宽。预期 5 个有效圈、4 个完整圈、第 6 圈保持率 83.3%、CE 均值约 90.23%。

```bash
# 平台入口
python -X utf8 plot_cycles.py examples/synthetic_official.csv examples/config_official.json /tmp/charge-out

# case.json + 独立校验
python -X utf8 scripts/run.py --input examples/case_official.json --out /tmp/charge-out-case
python -X utf8 scripts/validate.py --input examples/case_official.json \
  --result /tmp/charge-out-case/result.json --report /tmp/charge-out-case/validation.json

# 一键复现（含数值、gid、异常表断言）
python -X utf8 examples/reproduce.py
```

旧版回归样例 `examples/test.csv`（40 圈缺 21，2 mg）继续保留，见 `scripts/selftest.py`。

## 自测

```bash
python -X utf8 scripts/selftest.py
# SELF-TEST PASS
python -X utf8 examples/reproduce.py
# OFFICIAL SYNTHETIC REPRODUCE PASS
```

自测覆盖：旧版 case.json、挑战配置双列/缺圈/半圈、单列 CC+CV 拼接、无工步电流判别、中文列名 + Ah/g + mV、无质量降级、缺容量报错。

## 边界与限制

- 假设容量列在每工步/每圈内是累计容量；逐点增量容量需先转换。
- 多温度、多倍率不自动拆分；需要时请按分组分别调用。
- 电压只做 mV→V；不做参比电极换算。
- CE/保持率只使用配置口径与数据本身，不做异常点剔除。
