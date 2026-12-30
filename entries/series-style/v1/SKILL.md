---
name: series-figure-consistency
description: "G01 系列图版式与风格统一：为同一论文的多张科研图统一画布、字体、字号、线宽、配色、坐标轴风格与面板编号，保留原有科学内容与数据几何，并交付可复用的 style.json、逐图证据、单独的异常清单和满足 output_contract 的 result.json。"
version: 1.1.0
license: MIT
tags:
  - scientific-figures
  - series-style
  - bohrium-product-2026-12
triggers:
  - 同一论文的多张系列图需要统一画布、字体、字号、线宽、配色、坐标轴风格与面板编号，同时不得改动数据。
  - 科研图稿批量生产或新增、替换其中一张图稿后需要继续沿用既有素材与样式规则。
  - 需要可复现的确定性基线、逐图证据、单独的异常清单和 output_contract 字段自检。
inputs:
  - case.json
  - 图稿包/数据文件（见下文）
outputs:
  - figure.svg
  - figure.png
  - figures/<name>.svg
  - figures/<name>.png
  - style.json
  - style_report.json
  - issues.json
  - result.json
---

# G01 系列图版式与风格统一

## 何时使用

同一论文或研究汇报的多张系列图需要统一画布、字体、字号、线宽、配色、坐标轴风格与面板编号，同时不得改动数据；新增或替换一张图稿时，也要沿用已经确认的素材对应关系和样式规则。不用于从零编造科学内容、补数据点或改变实验曲线。

## 输入

`/input/case.json` 与 `task.md`；`figure_package` 指向的图稿包，或包含多张 `*.svg` 的目录；可选 `style_spec.json`、`style.json`、`color_map`、`palette` 和每张图声明的数据文件。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
python3 /skills/weekly-skill/scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
```

## 输出

- `figures/<name>.svg|png`（多图）；单图同时写 `figure.svg` / `figure.png` 别名。
- `style.json`：本次生效且可继续复用的样式配置（画布、字体栈、分角色字号、分角色线宽、配色、面板编号格式、导出 DPI、颜色映射与复用规则）。
- `style_report.json`：逐图、逐元素变更记录，含角色判定依据、数据几何哈希、逐图证据与跨图一致性汇总。
- `issues.json`：已修复问题（`fixed`）与未解决/存疑项（`anomalies`）分开存放。
- `result.json`：满足 `output_contract` 的字段、产物 sha256、逐图 evidence、`issues` 与 `anomalies` 分列。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json` 与 `task.md`，抄下 `output_contract` 的全部键名、类型提示和交付路径，原样保留；有歧义时以 `case.json` 与 `task.md` 为准。
2. 定位输入 SVG 与声明的数据文件；找不到时写 `status=empty`/`error` 或把缺失项放入 `missing` 与 `anomalies`，不生成假图。
3. 输入归一化：递归查找 SVG，按文件名自然排序；读取 `style`/`style_spec`/`target_style`/`series_style`，缺省为 180×120 mm、Arial、panel/title/axis/tick/annotation = 11/10/9/7.5/8 pt、axis/data/guide = 0.8/1.0/0.5 pt、300 dpi。若输入只有 `style.json`，同样按既有配置复用。
4. 逐图处理（见“方法要点”）：统一画布与 viewBox、按角色设置字体与字号、按角色设置线宽、合并近似色或应用 `color_map`、规范化或补齐面板编号。只改呈现属性，不改数据几何。
5. 交叉检查：对画布、字体族、分角色字号、分角色线宽、面板编号、颜色集合逐项比较；把未确认项与未解决项写入 `anomalies`，把已修复项写入 `issues`。
6. 写 `result.json`：`case_id`、`challenge_id`、`skill_version`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`evidence`（逐图）、`uncertainty`、`missing`、`change_records`、`issues`、`anomalies`、`validation`、`contract_compliance`，并按契约自动填好 `figure_svg`（全部 SVG 路径列表）、`figure_png`（全部 PNG 路径列表）、`style_config`、`style_report`、`issues` 等字段。
7. 运行 `validate.py`；结构错误退出 1。逐图 evidence 的检查项（几何哈希、画布、角色字号、角色线宽、PNG）必须全部为 `ok=true`。

## 方法要点

### 输入归一化
- 用 `SVGDocument` 解析 width/height/viewBox；把物理尺寸统一到 mm，保留原图宽高比，只改画布和 viewBox，不缩放数据坐标的相对关系。
- 通过 `computed()` 解析 CSS/继承/内联样式。

### 分角色样式
- 文本角色：`panel`（左上角单字母）、`title`（图框上方）、`axis`（图框外非纯数字标题，如 `2θ (degree)`）、`tick`（整段都是数字/科学计数法/百分号）、`annotation`（图框内注释）、`legend`（仅当样式给出 `legend` 字号且图框内文本同列对齐）。**刻度标签必须整段可解析为数值**；`2θ (degree)` 这类以数字开头的轴标题仍归 `axis`，并记录判定依据 `basis`。
- 按角色套用 `font_sizes_pt`，并统一 `font-family`；面板编号加粗。
- 线宽按元素角色设置：图框/图框边线 -> `axis`；图框内的曲线、柱、散点等标记 -> `data`；虚线或网格线 -> `guide`；无法归类的描边元素 -> 最近的目标线宽阶梯（`other`）。只在必要时改 `stroke-width`，不改 `d`/`points`。
- 颜色做 RGB 距离合并，距离阈值默认 18；有 `color_map` 时优先显式映射，不按语义猜色。调色板外且未被映射的颜色保留并列入 `anomalies`。
- 面板编号按 `panel_label_format` 规范化；已有编号保持位置，缺失时补在内容左上角。

### 逐项一致性与证据
- 跨图检查：画布 mm 尺寸、字体族、每个文本角色的实测字号、每个线宽角色的实测线宽、面板编号格式与唯一性、颜色集合、是否存在坐标轴框。
- 每张图在 `style_report.json` 的 `evidence` 中记录：数据几何前后哈希、画布变化、文本角色计数、角色字号实测值、角色线宽实测值、PNG 渲染器与 DPI；`result.json` 的 `evidence` 逐图引用源文件与产物 sha256。
- `issues.json` 的 `fixed` 与 `anomalies` 分开，`anomalies` 每项带 `status=flagged|unresolved`；`uncertainty` 只写真实的不确定处。

### 数据保持证明
- 对每个 `path/polyline/polygon/line/circle/ellipse/image` 的几何字段做多重集哈希；排除背景矩形。
- 输出前后哈希必须相等；任何几何改动都会使校验失败。
- `style_report.json` 逐图记录变更：元素 id/selector、属性、before、after、角色、理由。

### output_contract 字段自检
- `output_contract` 原样复制到 `result.json`。
- 键名匹配顺序：`*_svg`/含 `svg` -> 全部 SVG 路径列表；`*_png`/含 `png` -> 全部 PNG 路径列表；`style_config` -> 含 `path`/`sha256`/`style` 的对象（若契约写明是路径字符串则输出 `style.json`）；`style_report` -> 含 `path`/`summary`/`consistency`/`figures` 的对象（路径型契约则输出 `style_report.json`）；`issues` -> 已修复问题列表；`anomalies` -> 单独列表。
- 每个键做类型检查并写入 `contract_compliance.type_checks`；无法映射的键保留 `null`、写入 `unmapped` 并在 `anomalies` 标记，不伪造内容。

### 渲染
- 只从最终 SVG 渲染 PNG；渲染链 PyMuPDF -> cairosvg -> rsvg-convert -> inkscape，记录实际 renderer 和 DPI。

## 修复规则

- 只修复样式/画布/边距/字号/线宽/颜色/面板编号；绝不重绘数据、不改变坐标范围。
- 无法判定角色的文本用 `annotation` 回退并在 `anomalies` 标记 `text-role`。
- 颜色合并只对距离小于阈值且数量占优的近似色生效；语义色（如显著性红/蓝）不做合并。
- 画布比例变化时仅调整 viewBox 与 margin，不拉伸图形。

## 复用：新增或替换图稿

1. 保留上一次的 `/app/output/style.json`，作为新一批输入的 `style_spec` 传入，或把同样的 `style` 块写进新的 `case.json`。
2. 对新图稿只重新判定角色与差异项；`color_map`、`palette`、字号阶梯、线宽角色优先沿用，不另起一套颜色或字体。
3. 对整套图重新运行 `run.py` 与 `validate.py`，确认 `consistency.role_font_sizes_pt`、`consistency.role_line_widths_pt` 仍各只有一组取值，`anomalies` 中没有未处理的 `unresolved`。

## 失败处理

- SVG 无法解析：`status=error`，不输出伪造图。
- 找不到任何 SVG：`status=empty`。
- PNG 渲染器全部缺失：仍输出 SVG，`status=partial` 并在 `anomalies` 记 `render`/`unresolved`。
- 数据几何哈希变化：`validate.py` 退出 1。
- 声明的数据文件缺失：写入 `missing` 与 `anomalies`，不补造数据。
- `output_contract` 出现无法映射的键：保留 `null` 并标 `contract` 异常，不改键名。

## 边界与限制

CSS 选择器只覆盖常用子集（标签、类、id、内联、简单后代）；外部字体不做下载；文本 bbox 为估算值，不用于数据判定；图例文字只在样式给出 `legend` 字号且图框内文本同列对齐时归为 `legend`，不识别图例色块与条目对应关系；不生成新的科学内容。

## 依赖

Python 3.10+；标准库 `xml.etree.ElementTree`。PNG 渲染可选 PyMuPDF/cairosvg/rsvg-convert/Inkscape，缺失时降级为仅 SVG。

## 合成示例

`examples/case.json`、`fig1.svg`、`fig2.svg`、`synthetic_a.csv`、`synthetic_b.csv`：180×120 mm 目标，Arial，字号/线宽角色阶梯统一，曲线采样点逐点保持不变；自测生成 2 张 PNG，`run.py` 报告 27 项样式变更、10 组已修复问题、0 条异常，`status=ok`、`contract_compliance.ok=true`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/run.py --input examples/case.json --out /tmp/out
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json \
  --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测同时覆盖一个边界契约：`style_config` 描述为路径字符串、存在未知契约键、声明的数据文件缺失；未知键保持 `null` 并进入 `anomalies`。自测只验证合成样例，不代表官方评分。
