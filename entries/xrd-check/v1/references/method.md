# 方法说明：S01 XRD 双面板图稿自查与修复

## 目标

按 `data.json` 检查约定双面板 XRD 图稿包（`figure.svg` + `figure.png`），只修复错误标注、
颜色、刻度、字号、上下标与文字排版，保持实验曲线几何和正确的卡片竖线坐标，并从最终
`figure.svg` 重新导出 300 dpi 的 `figure.png`。

## 输入与元素识别

- 输入：`data.json`（`column`、`width_cm`、`panels.a/b.x_range`、`samples[]`）、
  `figure.svg`、`figure.png`。
- 元素 id：`curve-a{i}`、`curve-b{i}`、`sticks-{i}`、`card-{i}`、`name-{i}`、
  `plabel-{i}-{j}`、`legend-{i}`、`leghandle-{i}`、`xtick-a{k}`、`xtick-b{k}`、
  `xlabel-a/b`、`ylabel-a/b`、`panel-a/b`。
- id 可以在外层 `<g>` 或元素自身；脚本统一收集文本、路径/线段、有效继承样式。

## 算法

### 1. 样式与文本解析

- 沿祖先链合并 `fill`、`stroke`、`font-size`、`text-anchor`、`baseline-shift`、`dy`。
- 字号物理 pt = `font_size_user * pt_per_unit`，其中 `pt_per_unit` 由 SVG
  `width/height` 物理尺寸与 `viewBox` 计算；同时保留对“font-size 数值直接表示 pt”的
  兼容判定。
- 下标识别：Unicode 下标字符（₀–₉）与 `<tspan baseline-shift="sub">` / 正 `dy`。

### 2. 坐标轴标定

- 找出带描边、无填充或白填充的绘图区矩形；若找不到，则用分图曲线端点包围盒。
- 对每个分图，用该分图曲线采样点落入矩形的比例选择对应边框，避免与另一分图/图例框混淆。
- 用 `x_range` 建立线性映射：`x = left + (v - xmin)/(xmax - xmin) * (right - left)`。
- `sticks` 与 `plabel` 的所属分图按几何包含关系自动判断（兼容 (a)/(b) 位置变化）。

### 3. 检查与修复

- **样品名** `name-{i}` / **图例** `legend-{i}`：ASCII 归一化后与 `samples[i-1].name`
  比较；不同则改写并恢复化学式下标；`name` 还检查右对齐与曲线右端上方位置。
- **标准卡片** `card-{i}`：与 `card.name` 比较；化学式计量数下标、`PDF#` 编号必须正常。
- **颜色一致性**：同一样品取 `curve-a`、`curve-b`、`name`、`card`、`leghandle` 的
  多数颜色，离群元素改到规范色；曲线只改 `stroke`，不改几何。
- **峰位标注** `plabel-{i}-{j}`：按 `peaks` 排序对应，显示保留一位小数；数值偏差
  >0.05 改写；横向偏离标定峰位 >1% 绘图区宽则移动；标签 bbox 底端落到峰顶下方则上移。
- **卡片竖线** `sticks-{i}`：过滤出所在分图 `x_range` 内的 `card.two_theta`，排序后与
  竖线中心一一比较，超出容差则按标定横坐标平移（保持 y、颜色、数量）。
- **横轴刻度** `xtick-a/b{k}`：用刻度锚点位置反算 2θ 值；若刻度位置等间距而文字不等
  间距，改写文字；若文字等间距而位置不等间距，按文字值移动刻度；数值格式沿用同分图
  整数/小数约定。
- **字号**：6–8 pt，越界收紧到 6 或 8 pt；化学式下标可更小。
- **文字排版**：超出画布平移回内；文字与文字强重叠时结合角色规范位置判断被移动元素；
  文字核心区域被曲线/边框穿过时判压线并移回规范位置。
- **PNG**：读取输入 PNG 的 dpi、dpi 元数据、像素宽度与宽高比；低于 300 dpi、缺 dpi、
  `像素宽度/dpi` 不等于 `width_cm` 或宽高比异常时记录 `figure.png` 问题；输出总是以
  300 dpi 从最终 SVG 重渲染并写 dpi 元数据。

### 4. 不变量与输出

- 曲线几何哈希（曲线 `d`/`points`）修复前后相同。
- 元素 id 集合、`<text>` 元素数量修复前后相同。
- `issues.json` 为 `{element, problem, fix}` 数组，同一元素多问题合并一条。
- `result.json` 记录 artifacts/sha256、sources、change_records、checks、validation。

## 不确定度

- 文本 bbox 为字宽近似，非真实字体度量；旋转文本、特殊字体回退时位置/重叠判断为估计。
- 两个无数据锚点的自由文本重叠且无法区分移动方时，不自动归因以避免误报。
- 卡片竖线数量与 `card.two_theta` 过滤结果不一致时，仅做保守匹配，不增删竖线。

## 可复现性

- 不使用随机数，不联网；同样的输入产生同样的 SVG/JSON（时间戳除外）。
- PNG 只从最终 SVG 渲染；输出 SVG 文本保持可编辑。
