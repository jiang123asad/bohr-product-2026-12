---
name: series-figure-consistency
description: "G01 系列图版式与风格统一：同一论文的多张系列图需要统一画布、字体、字号、线宽、配色与面板编号，同时不得改动数据。"
version: 1.0.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - 同一论文的多张系列图需要统一画布、字体、字号、线宽、配色与面板编号，同时不得改动数据。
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

# G01 系列图版式与风格统一

## 何时使用

同一论文的多张系列图需要统一画布、字体、字号、线宽、配色与面板编号，同时不得改动数据。

## 输入

`figure_package` 指向的图稿包，或包含多张 `*.svg` 的目录；可选 `style_spec.json`。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```



## 输出

`figure.svg`/`figure.png`（单图）或 `figures/<name>.svg|png`（多图），`style.json`，`style_report.json`，`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 输入归一化
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 输入归一化
- 递归查找包内 SVG；按文件名自然排序，单图时同时写 `figure.svg/png` 别名。
- 读取 `style_spec`/`style`/`target_style`：`canvas_mm`、`margin_mm`、`font_family`、`font_roles`、`font_sizes_pt`、`line_widths_pt`、`palette`、`panel_labels`、`dpi`。缺省值：180×120 mm、Arial、7/8/9/10 pt、0.5/0.75/1.0/1.5 pt、300 dpi。

### 版式与样式
- 用 `SVGDocument` 解析 width/height/viewBox；把物理尺寸统一到 mm，保留原图宽高比，只改画布和 viewBox，不缩放数据坐标的相对关系。
- 通过 `computed()` 解析 CSS/继承/内联样式；按角色（标题、轴标题、刻度、图例、注释）套用字号阶梯。
- 线宽量化到最近的目标阶梯；仅改 `stroke-width`，不改 `d`/`points`。
- 颜色做 RGB 距离合并，距离阈值默认 18；生成显式 `color_map`，把近似色映射到调色板，不按语义猜色。
- 面板编号 `(a)`–`(z)` 只在缺失时补，已有编号保持文本和位置，除非与目标格式冲突。

### 数据保持证明
- 对每个 `path/polyline/polygon/line/circle/ellipse` 的几何字段做多重集哈希；排除背景矩形和坐标轴框。
- 输出前后哈希必须相等；任何几何改动都会使校验失败。
- `style_report.json` 逐图记录变更：元素 id、属性、before、after、理由。

### 渲染
- 只从最终 SVG 渲染 PNG；渲染链 PyMuPDF → cairosvg → rsvg-convert → inkscape，记录实际 renderer 和 DPI。

## 修复规则

- 只修复样式/画布/边距/字号/线宽/颜色/面板编号；绝不重绘数据、不改变坐标范围。
- 无法判定角色的文本不改字号，标记 `flagged`。
- 颜色合并只对距离小于阈值且数量占优的近似色生效；语义色（如显著性红/蓝）不做合并。
- 画布比例变化时仅调整 viewBox 与 margin，不拉伸图形。

## 失败处理

- SVG 无法解析：`status=error`，不输出伪造图。
- 找不到任何 SVG：`status=empty`。
- PNG 渲染器全部缺失：仍输出 SVG，`status=partial` 并记录 `renderer=unavailable`。
- 数据几何哈希变化：`validate.py` 退出 1。

## 边界与限制

CSS 选择器只覆盖常用子集（标签、类、id、内联、简单后代）；外部字体不做下载；文本 bbox 为估算值，不用于数据判定。

## 依赖

Python 3.10+；标准库 `xml.etree.ElementTree`。PNG 渲染可选 PyMuPDF/cairosvg/rsvg-convert/Inkscape，缺失时降级为仅 SVG。

## 合成示例

`examples/fig1.svg` 与 `fig2.svg`：180×120 mm 目标，Arial，字号/线宽阶梯统一，曲线采样点逐点保持不变；自测生成 2 张 PNG，`run.py` 报告 26 项样式变更，`status=ok`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
