---
name: xrd-figure-selfcheck
description: "S01 XRD 双面板图自检与修复：XRD 图需要核对峰位标注、样品名、标准卡号、图例颜色、坐标刻度，并保持实验曲线不被重绘。"
version: 1.0.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - XRD 图需要核对峰位标注、样品名、标准卡号、图例颜色、坐标刻度，并保持实验曲线不被重绘。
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

# S01 XRD 双面板图自检与修复

## 何时使用

XRD 图需要核对峰位标注、样品名、标准卡号、图例颜色、坐标刻度，并保持实验曲线不被重绘。

## 输入

图稿包中的 `data.json` + `figure.svg`，可选原始 `figure.png`；`data.json` 支持 `samples/series/curves/patterns` 等别名。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```

任务专用入口：`scripts/fix_figure.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.png`、`issues.json`、`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 数据归一化
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 数据归一化
- 样品字段兼容 `samples|series|curves|patterns|datasets`；名称 `name|sample|label`；颜色 `color|stroke|hex`；峰 `peaks|reflections|markers`；卡号 `card|pdf_card|standard_card`。
- 峰支持数值或 `{x, label, show}`；x 轴范围 `xlim|x_range`；刻度 `xticks`；轴标题 `xlabel/ylabel`；DPI `dpi|export_dpi`。

### 图解析
- 解析全部文本、曲线（polyline/path）和图例色块；用最大描边矩形 `find_plot_box` 找绘图区。
- 用 `xlim` 建立像素→2θ 的线性标定；峰标签按“数值接近”或“像素位置接近”匹配，匹配前排除刻度文本和标准卡号。
- 样品归属优先用文本填充色，其次用最近曲线；避免上下堆叠曲线把标签分错样品。

### 检查与修复
- 样品名：精确匹配；近似拼写（相似度≥0.8）改写；缺失时在绘图区左上补标签。
- 峰标注：数值错误改写数值；hkl 错误改写 hkl；位置偏差超过绘图区宽度 2% 时移动 x；缺失的峰在已有同组标注时补。
- 标准卡：`\d{2}-\d{3}-\d{4}`；错误卡号按样品顺序改写；缺失时补 `PDF#...`。
- 图例：颜色距离 >25 时改色块/曲线 stroke；标签错配时改写。
- 坐标刻度：按标定值反算，偏差超过范围 3% 时改写刻度文本；轴标题与 data.json 不一致时改写。
- 额外峰标注：无法在 data.json 找到对应峰的，保留原文并标 `flagged`，不删除。

### 曲线保持
- 对全部 path/polyline/line/circle 几何字段做哈希，修复前后必须一致。
- 曲线只允许改 `stroke` 颜色，不允许改 `d`/`points`。
- 若 data.json 提供 x/y 数组，可计算提取曲线与数据的相关系数；`r<0.95` 仅标记，不重绘。

## 修复规则

- 只改文本、颜色、标签位置；实验曲线几何保持不变。
- 没有 data.json 时只做通用 SVG 检查，`status=partial`，不猜峰位/样品名。
- 缺失峰标注仅在“同一 series 已有标注”或 `annotate_peaks=true` 时补，避免给未标注的图强行加字。
- 标准卡归属无法唯一判定时按纵向顺序配对并在 evidence 说明。

## 失败处理

- 无 `figure.svg`：`status=empty`，`missing=[figure.svg]`。
- `data.json` 缺失：仍输出图，`status=partial`。
- SVG 无法解析：`status=error`，退出 1。
- 曲线哈希变化：`validate.py` 退出 1。

## 边界与限制

峰匹配以 2θ 数值和像素位置为主，不解析晶体结构；hkl 只做字符串/数值一致性检查；标准卡号不联网校验。

## 依赖

Python 3.10+；标准库 ElementTree。PNG 渲染需要 PyMuPDF/cairosvg/rsvg-convert/Inkscape 之一。

## 合成示例

`examples/data.json` + `figure.svg`：2 个样品、各 4 个峰；制造样品名拼写、峰数值错误、峰标签错位、卡号错误/缺失、图例色差、刻度错误。自测检出并修复 11 项，曲线几何哈希不变，200 dpi PNG 尺寸正确；删除 data.json 时降级为 `partial`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
