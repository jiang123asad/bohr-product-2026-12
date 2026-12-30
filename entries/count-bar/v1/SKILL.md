---
name: sample-count-errorbars
description: "S04 样本量、误差棒与统计标注：分组柱状图需要核对每组 n、误差棒类型（SD/SEM/CI95）、柱高、散点和显著性，且不能臆造原始数据。"
version: 1.0.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - 分组柱状图需要核对每组 n、误差棒类型（SD/SEM/CI95）、柱高、散点和显著性，且不能臆造原始数据。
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

# S04 样本量、误差棒与统计标注

## 何时使用

分组柱状图需要核对每组 n、误差棒类型（SD/SEM/CI95）、柱高、散点和显著性，且不能臆造原始数据。

## 输入

长表 `group,value[,subject]` 或汇总表 `group,mean[,sd,sem,ci,n]` + 配置（error_type、comparisons、y_label）。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```

任务专用入口：`scripts/plot_grouped.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.png`、`stats.json`、`issues.json`、`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 输入模式
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 输入模式
- 有 `value` 列：原始观测模式；按组计算 n、mean、样本 SD（n−1）、SEM=SD/√n、CI95=t(0.975,n−1)×SEM。
- 只有 `mean`：汇总模式；可用 `sd`、`sem`、`ci_low/high`、`n`，缺 SEM 时由 SD/√n 推导，缺 SD 时由 SEM×√n 推导；不能从 mean 反推 n。
- 汇总列与原始观测同时存在时，逐组比较 declared n/mean/SD/SEM，偏差记 `declared_*_mismatch`，以原始观测为准。

### 图
- 柱高 = 组均值；误差棒按 `error_type`（SD/SEM/CI95）；原始模式叠加抖动散点（真实观测，不生成合成点）。
- 每组下方显示 `n=...`；n 缺失时不显示。
- 显著性：原始数据用 Welch t 检验；汇总模式仅在 mean/SEM/n 齐全时做近似并标注 `unverified`；p 缺失不画括号。
- 星号：`*** p<0.001`、`** p<0.01`、`* p<0.05`、`ns`。

### 报告
- `stats.json`：每组 n/mean/sd/sem/ci95/error_value/error_type/source、检验结果、声明列、行数/分隔符/编码。
- `issues.json`：样本量、均值、误差、显著性不可用等问题。

## 修复规则

- 有原始数据才重算；汇总模式只做代数换算并在 source/uncertainty 标明。
- 不根据均值/误差反推 n，不补散点，不伪造 p 值。
- 柱高与误差棒只由统计表驱动；同一组柱高、散点、n 标签必须一致。
- 显著性检验缺少足够数据时只标记，不画括号。

## 失败处理

- 无 group 列：`status=error`。
- 无 value 且无 mean：`status=error`。
- 汇总缺 n：`sample_size_missing`，不显示 n，`status=partial`。
- 缺误差：`error_bar_unavailable`，不画误差棒。
- 声明值与原始不符：`flagged`，重算值用于绘图。

## 边界与限制

Welch t 检验假设两组独立；配对/重复测量需在配置中说明，当前不自动识别 subject 做配对检验。汇总模式的 p 值只是近似。

## 依赖

Python 3.10+；matplotlib、numpy；scipy 可选（t 分布、Welch 检验），缺失时用正态近似。

## 合成示例

`examples/raw.csv`：4 组 n=8/12/10/9，Control 均值 9.94975；SEM 与 SD/√n 一致；3 个 Welch 检验 p=0.00109/0.51885/0.08079。另测声明 n=7 与原始 n=12 冲突（flagged，仍用 12）、汇总表（partial，SEM 由 SD 推导）、缺 n（无 `n=` 标签）。`SELF-TEST PASS`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
