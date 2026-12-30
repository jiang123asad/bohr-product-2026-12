# 方法说明：G01 系列图版式与风格统一

## 目标

同一论文的多张系列图需要统一画布、字体、字号、线宽、配色、坐标轴风格与面板编号，同时不得改动数据；新增或替换图稿时继续沿用已确认的素材对应关系与样式规则。

## 输入与归一化

`/input/case.json` 与 `task.md`；`figure_package` 指向的图稿包，或包含多张 `*.svg` 的目录；可选 `style_spec.json`/`style.json`、`color_map`、`palette` 与每张图声明的数据文件。

- 递归查找包内 SVG；按文件名自然排序，单图时同时写 `figure.svg/png` 别名。
- 读取 `style_spec`/`style`/`target_style`/`series_style`：`canvas_mm`、`margin_mm`、`font_family`、`font_sizes_pt`、`line_widths_pt`、`palette`、`panel_labels`、`dpi`。缺省值：180×120 mm、Arial、panel/title/axis/tick/annotation = 11/10/9/7.5/8 pt、axis/data/guide = 0.8/1.0/0.5 pt、300 dpi。

## 算法

### 版式与分角色样式
- 用 `SVGDocument` 解析 width/height/viewBox；把物理尺寸统一到 mm，保留原图宽高比，只改画布和 viewBox，不缩放数据坐标的相对关系。
- 通过 `computed()` 解析 CSS/继承/内联样式；文本按 `panel/title/axis/tick/annotation`（样式给出 `legend` 字号且图框内文本同列对齐时加 `legend`）分角色套用字号阶梯并记录判定依据 `basis`。刻度标签必须整段是数值（含科学计数法与百分号），`2θ (degree)` 这类以数字开头的轴标题归 `axis`。
- 描边元素按 `axis/data/guide/other` 分角色设置线宽：图框与图框边线为 `axis`，图框内曲线/柱/散点等标记为 `data`，虚线为 `guide`，其余按最近目标阶梯。只改 `stroke-width`，不改 `d`/`points`。
- 颜色做 RGB 距离合并，距离阈值默认 18；有 `color_map` 时优先显式映射，不按语义猜色；调色板外且未映射的颜色保留并列入 `anomalies`。
- 面板编号 `(a)`–`(z)`/`A` 等只在缺失时补；已有编号保持位置，格式不一致时按 `panel_label_format` 规范化。

### 逐项一致性检查
- 跨图比较：画布 mm 尺寸、字体族、每个文本角色的实测字号、每个线宽角色的实测线宽、面板编号格式与唯一性、颜色集合、坐标轴框是否存在。
- 检查结果写入 `style_report.json.consistency` 与 `result.json.consistency`；由 `validate.py` 独立复核。

### 数据保持证明
- 对每个 `path/polyline/polygon/line/circle/ellipse/image` 的几何字段做多重集哈希；排除背景矩形。
- 输出前后哈希必须相等；任何几何改动都会使校验失败。
- `style_report.json` 逐图记录变更：元素 id/selector、属性、before、after、角色、理由，以及逐图 `evidence`（数据哈希、画布、角色字号/线宽实测值、PNG renderer/DPI）。
- `result.json.evidence` 逐图引用源文件与产物 sha256。

### output_contract 自检与异常分列
- `output_contract` 原样复制到 `result.json`；`figure_svg`/`figure_png` 填全部图的路径列表；`style_config`/`style_report` 填带 `path`/`sha256` 的对象（路径型契约输出 JSON 路径）；`issues` 填已修复问题。
- `contract_compliance` 记录每个键的填写与类型检查结果；无法映射的键保持 `null`、列入 `unmapped` 并在 `anomalies` 标记。
- `issues.json` 的 `fixed` 与 `anomalies` 分列，后者每项带 `status=flagged|unresolved`；`missing`/`uncertainty` 只写实际缺失与不确定处。

### 渲染
- 只从最终 SVG 渲染 PNG；渲染链 PyMuPDF → cairosvg → rsvg-convert → inkscape，记录实际 renderer 和 DPI。

## 不确定度

- 所有坐标/像素类结果都带像素量化或 bbox 估算误差；报告中逐项给出，不把估算写成精确值。
- 缺失数据、缺失标定、缺失字体、缺失像素尺寸、角色回退都进入 `uncertainty`/`missing`/`anomalies`，而不是被默认值掩盖。
- 统计类结果注明是“原始观测重算”还是“汇总表代数换算/近似”。

## 可复现性

- 不使用随机数；如绘图需要抖动（散点），固定随机种子并在报告中说明。
- 输出 SVG 中的文本保持可编辑；PNG 只从最终 SVG 渲染。
- `result.json` 记录 `skill_version`、源文件、产物 sha256 和验证摘要。
- 新增或替换图稿时沿用既有 `style.json`，重新运行 `run.py` 与 `validate.py`，确认角色字号/线宽仍各只有一组取值。
