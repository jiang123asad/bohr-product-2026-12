# 方法说明：G01 系列图版式与风格统一

## 目标

同一论文的多张系列图需要统一画布、字体、字号、线宽、配色与面板编号，同时不得改动数据。

## 输入与归一化

`figure_package` 指向的图稿包，或包含多张 `*.svg` 的目录；可选 `style_spec.json`。

## 算法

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

## 不确定度

- 所有坐标/像素类结果都带像素量化或 bbox 估算误差；报告中逐项给出，不把估算写成精确值。
- 缺失数据、缺失标定、缺失字体、缺失像素尺寸都进入 `uncertainty`/`missing`，而不是被默认值掩盖。
- 统计类结果注明是“原始观测重算”还是“汇总表代数换算/近似”。

## 可复现性

- 不使用随机数；如绘图需要抖动（散点），固定随机种子并在报告中说明。
- 输出 SVG 中的文本保持可编辑；PNG 只从最终 SVG 渲染。
- `result.json` 记录 `skill_version`、源文件、产物 sha256 和验证摘要。
