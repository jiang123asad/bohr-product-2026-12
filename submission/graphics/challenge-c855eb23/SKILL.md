---
name: battery-cycling-figure
description: "S02 电池充放电/循环性能图：需要从电池测试 CSV 生成电压-容量曲线与循环性能图，核对单位、循环数、保持率和库伦效率。"
version: 1.0.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - 需要从电池测试 CSV 生成电压-容量曲线与循环性能图，核对单位、循环数、保持率和库伦效率。
  - 科研图稿批量生产
  - 需要可复现的确定性基线 + 不确定度报告
inputs:
  - case.json
  - 图稿包/数据文件（见下文）
outputs:
  - figure.svg
  - figure.png
  - result.json
---

# S02 电池充放电/循环性能图

## 何时使用

需要从电池测试 CSV 生成电压-容量曲线与循环性能图，核对单位、循环数、保持率和库伦效率。

## 输入

测试记录 CSV/TSV + 绘图配置 JSON（活性物质质量、容量类型、误差/保持率基准、目标循环、选中循环）。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```

任务专用入口：`scripts/plot_cycles.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.png`、`figure_info.json`、`issues.json`、`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 表格解析
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 表格解析
- 列名兼容中英文与单位后缀：`Cycle|循环`、`Step|工步|Mode`、`Capacity(mAh)|容量`、`Voltage(V)|电压`、`Current(mA)|电流`、`Coulombic Efficiency(%)|库伦效率`。
- 工步优先用 `Step` 文本判断 charge/discharge/rest；无工步时用电流符号（可配置 `current_sign`）；两者都没有则全部按 discharge 处理并声明。

### 单位与指标
- 容量单位从表头括号或 `capacity_unit` 读取：`mAh`、`Ah`、`µAh`、`mAh/g`。
- 若给 `active_mass_mg`，比容量 = 容量(mAh) / 质量(g)；未给质量且不是比容量单位时，只画 mAh，绝不假设质量。
- 每循环充电容量 = charge 段最大值；放电容量 = discharge 段最大值；按 `capacity_type` 选择。
- 保持率 = Q(target)/Q(base)×100；base 可为 `first` 或指定循环；目标循环缺失时返回 null，不插值。
- 库伦效率 = discharge/charge×100（可配置反向），记录均值/min/max/n。

### 图
- 面板 (a)：选中循环的电压-容量曲线，charge 实线、discharge 虚线，颜色按循环渐变，端点标循环号。
- 面板 (b)：容量-循环散点/线 + 右轴库伦效率；缺失循环用 `None` 断开，不用直线跨过。
- 轴标题、单位、图例、面板编号、保持率注释齐全；宽度由 `figure_width_mm` 控制。

### 记录
- `figure_info.json` 记录列映射、单位换算、活性质量、每循环统计、缺失循环、配置回显、渲染器/DPI。

## 修复规则

- 只修复标注/布局/单位表达，不改原始测量值。
- 缺失循环保持缺口并在报告中列出，不插值、不补点。
- 目标循环不存在时保持率为 null，不用邻近循环替代。
- 无活性质量时降级为 mAh 并标注不确定。

## 失败处理

- 无 CSV：`status=empty`。
- 缺 cycle/capacity 列：`status=error` 或 `empty`，不生成图。
- 无 Step/Current：全部按 discharge，`status=partial` 并在 uncertainty 说明。
- 目标循环缺失：对应保持率 null，`status=partial`。

## 边界与限制

假设容量列在每段内是累计容量；若仪器输出的是逐点增量容量，需要先在配置中说明/预处理。多电流倍率、温度分组暂不自动拆分。

## 依赖

Python 3.10+；matplotlib、numpy（绘图）。PNG 渲染需要 PyMuPDF 等。

## 合成示例

`examples/test.csv`：40 个循环（缺 21），每循环 7 点充电 + 7 点放电；2 mg 活性物质。自测得到首圈放电 1425 mAh g⁻¹、第 40 圈保持率 92.2%、39 个有效循环；无质量时降级 mAh；缺容量列时 `empty/error`。`SELF-TEST PASS`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
