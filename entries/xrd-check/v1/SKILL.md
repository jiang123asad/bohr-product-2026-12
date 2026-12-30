---
name: xrd-figure-selfcheck
description: "S01 XRD 双面板图稿自查与修复：按 data.json 核对峰位标注、样品名、标准卡片、颜色、刻度、字号与上下标，保留曲线几何，重导出 300 dpi 位图，并输出逐元素 issues.json。"
version: 1.1.0
license: MIT
tags:
  - scientific-figures
  - xrd
  - figure-selfcheck
  - bohrium-product-2026-12
triggers:
  - XRD 双面板图稿需要按 data.json 核对并修复峰位标注、样品名、PDF 标准卡片编号、图例颜色、坐标刻度或字号。
  - 需要在不改动实验曲线几何的前提下修复 figure.svg，并从修复后的 SVG 重新导出 300 dpi 的 figure.png。
  - 需要按元素 id 输出可直接评测的 issues.json（element、problem、fix 数组）。
inputs:
  - 图稿包目录（figure.svg、data.json、figure.png、可选 tools/svg2png.py）
  - 可选 case.json（仅用于旧版通用流程与 result.json 的 output_contract）
outputs:
  - figure.svg
  - figure.png
  - issues.json
  - result.json
---

# S01 XRD 双面板图稿自查与修复

## 何时使用

处理约定双面板模板的 XRD 图稿包：分图 (a) 为全谱、分图 (b) 为局部放大，元素使用固定 id。
任务是以 `data.json` 为唯一依据，找出并修复标注与排版错误，同时保持原本正确的曲线数据、
曲线坐标和卡片竖线坐标不变。不用于自动鉴定未知物相、晶体结构分析或从零重绘 XRD 曲线。

## 入口与调用方式（评测契约）

Skill 根目录直接提供 `fix_figure.py`（同时保留 `scripts/fix_figure.py` 包装）：

```bash
python -X utf8 fix_figure.py <图稿包目录> <输出目录>
```

- `<图稿包目录>`：包含 `figure.svg`、`data.json`、`figure.png`（可选 `tools/svg2png.py`）。
- `<输出目录>`：自动创建，写出 `figure.svg`、`figure.png`、`issues.json`（数组）、`result.json`。
- 全部逻辑为确定性脚本，不依赖随机数、不联网、不需要运行时 AI 现写代码。
- 依赖：Python 3.10+ 标准库；PNG 渲染优先 PyMuPDF（`pymupdf`/`fitz`），备用 cairosvg、
  rsvg-convert、Inkscape；PNG dpi 元数据写入使用 Pillow。

## 输入 data.json 字段

```json
{
  "column": "single",
  "width_cm": 8.3,
  "panels": {"a": {"x_range": [20, 70]}, "b": {"x_range": [28.5, 32.5]}},
  "samples": [
    {
      "name": "Vac",
      "two_theta": [20.0, 20.03],
      "intensity": [0.01, 0.02],
      "peaks": [30.52, 51.06],
      "card": {"name": "In2O3 PDF#71-2194", "two_theta": [21.5, 30.58], "intensity": [12, 100]}
    }
  ]
}
```

- `samples` 数组顺序对应样品编号 `i = 1, 2, ...`。
- `peaks` 是分图 (a) 中需要标注的峰位；标注显示保留一位小数（如 `30.5`）。
- `card` 可省略；`card.name` 同时包含化学式与卡片号，`card.two_theta` 对应参考卡片竖线。
- `column` 与 `width_cm` 决定画布物理宽度和 PNG 目标像素宽度；缺省时按
  `single -> 8.3 cm`、`double -> 17.1 cm`。

## SVG 元素 id 契约

| 元素 id | 含义 | 主要核对内容 |
|---|---|---|
| `curve-a{i}` / `curve-b{i}` | 样品 `i` 在 (a)/(b) 的曲线 | 只允许改 stroke 颜色，禁止改 `d`/`points` 几何 |
| `sticks-{i}` | 样品 `i` 的参考卡片竖线 | 竖线横坐标 vs `card.two_theta` 与所在分图轴标定 |
| `card-{i}` | 卡片名称/编号 | 文本 vs `card.name`；化学式计量数下标；PDF# 编号不得为下标 |
| `name-{i}` | (a) 中曲线右端上方样品名（右对齐） | 文本、颜色、右对齐与右端上方位置 |
| `plabel-{i}-{j}` | 样品 `i` 第 `j` 个标注峰的 2θ 值（峰顶正上方） | 数值 vs `peaks[j-1]`；横向位置 vs 标定峰位；纵向在峰顶上方 |
| `legend-{i}` / `leghandle-{i}` | (b) 图例文字 / 线段 | 文字、颜色一致性与对齐 |
| `xtick-a{k}` / `xtick-b{k}` | (a)/(b) 横轴第 `k` 个刻度数字 | 刻度位置反算值 vs 刻度文字；必要时修正文字或位置 |
| `xlabel-a/b`、`ylabel-a/b` | 坐标轴标题 | 与 data.json（若提供）或两分图一致性 |
| `panel-a` / `panel-b` | 分图编号 | `(a)` / `(b)` |

元素 id 可在外层 `<g id="...">` 上，也可直接在文本/路径元素上；脚本两种结构都支持。
修复必须保留画布尺寸、全部元素 id、文字元素数量以及原本正确的曲线/竖线坐标。

## 工作流

1. 定位输入：`figure.svg`（必需）、`data.json`、`figure.png`；识别是否为本任务模板
   （存在 `panel-a`、`curve-a1`、`plabel-*`、`leghandle-*` 等 id）。
2. 解析 SVG：继承父级/组上的 fill、stroke、font-size；解析 `tspan` 的
   `baseline-shift`、`dy` 与 Unicode 下标；解析路径/折线点坐标。
3. 标定坐标轴：从两个分图边框矩形（或曲线端点）确定绘图区，用 `panels.a/b.x_range`
   建立 `x <-> 2θ` 线性映射；`sticks` 与 `plabel` 所在分图按几何包含关系自动判定。
4. 逐类核对并只改错误属性：
   - 样品名/图例文字 vs `samples[i-1].name`；
   - 卡片名称/编号 vs `card.name`；
   - 化学式计量数下标与 PDF 卡片号非下标；
   - 同一样品在 curve-a/b、name、card、leghandle 上的颜色一致性（多数颜色为准）；
   - 峰位标注数值、峰顶横向位置、峰顶上方纵向位置；
   - 参考卡片竖线位置 vs `card.two_theta`；
   - 横轴刻度数字 vs 由刻度位置反算的 2θ 值（位置被移动时反向修正位置）；
   - 字号 6–8 pt；
   - 文字重叠、压线（与曲线/边框相交）与超出画布；
   - 输入 `figure.png` 的 dpi、dpi 元数据、像素宽度/dpi 与 `width_cm`、宽高比。
5. 保存修复后的 `figure.svg`；校验曲线几何哈希、元素 id 集合、文字元素数量均未改变。
6. 仅从最终 `figure.svg` 以 300 dpi 重新渲染 `figure.png`，写入正确 dpi 元数据，并复核
   `像素宽度 / dpi == width_cm`。
7. 写 `issues.json`：JSON 数组，每项只含 `element`、`problem`、`fix` 三个字段；
   `element` 为出错元素 id，PNG 问题固定为 `"figure.png"`。同一元素多个问题合并为一条。
8. 写 `result.json`：`status`、`summary`、`artifacts`（含 sha256）、`sources`、`change_records`、
   `checks`、`validation`、`output_contract`（若存在 case.json 则原样保留）。

## 判定与修复规则

- **数据优先**：峰位、样品名、卡片名/竖线、刻度位置均以 `data.json` 与 `panels.x_range` 为准。
- **只修不重绘**：实验曲线 `d`/`points` 字节级不变；仅允许改曲线 `stroke` 颜色。
- **不增删文字**：仅改写已有文字内容、fill、font-size、x/y；不新建或删除 `<text>`。
- **下标规范**：化学式（如 `Co9S8`、`In2O3`）的计量数转为下标（Unicode 下标如 `Co₉S₈`）；
  卡片中的 `PDF#71-2194` 等编号保持正常字号。若原文使用 `<tspan baseline-shift="sub">`
  且符合规范则保留其结构。
- **字号**：按物理 pt（`font-size * viewBox` 换算到 mm）判断 6–8 pt；若模板直接在
  `font-size` 数值中表示 pt，则兼容按声明数值判断。超出时收紧到 6 或 8 pt。
- **颜色**：同一样品取 curve-a、curve-b、name、card、leghandle 的多数颜色；离群元素改到规范色。
- **PNG**：无论输入 PNG 是否合规，最终都从修复后的 SVG 以 300 dpi 重渲染；仅当输入 PNG
  存在低分辨率、dpi 元数据缺失/错误、像素宽度与 `width_cm` 不一致或宽高比异常时，才在
  `issues.json` 记录 `figure.png`。
- **坐标刻度**：用分图边框/曲线端点与 `x_range` 标定；刻度位置反算值与显示值偏差超过
  轴范围 0.3% 时判错，并根据刻度位置/数值的等间距结构区分“文字错”与“位置错”。
- **重叠/压线**：文字 bbox 高度重叠时结合角色规范位置判定被移动的元素；文字核心区域
  被曲线或边框穿过时判压线并移回规范位置。避免对合法的相近刻度/图例间距误报。

## 失败处理

- 无 `figure.svg`：写 `status=empty`、`missing=[figure.svg]`、`issues.json=[]`。
- SVG 无法解析或渲染器全部缺失：写 `status=error/partial` 与 `validation`，不伪造结果。
- `data.json` 缺失：仅做通用排版检查，`status=partial`，不猜测峰位/样品名/卡片号。
- 曲线几何哈希或元素 id 变化：`validation.ok=false`，`result.json` 记录失败项。

## 合成示例与自测

`examples/template/` 提供单栏 8.3 cm 的合成双面板模板（`data.json`、`figure_clean.svg`、
含 11 项图稿错误 + 低 dpi PNG 的 `figure.svg`）。`examples/` 另保留旧版通用自测样例。

```bash
python -X utf8 scripts/selftest_template.py   # 精确模板端到端：12 项问题、幂等、0 误报
python -X utf8 scripts/selftest.py            # 旧版通用流程回归
python -X utf8 fix_figure.py examples/template /tmp/xrd_out
```

自测验证的是合成样例与自造边界，不代表官方评分。

## 边界与限制

- 仅处理约定双面板模板与给定 id；不识别未知物相、不做晶体结构分析、不联网校验 PDF 卡片。
- 不重绘或修正实验曲线本身；若 `data.json` 与曲线形状矛盾，只保持几何并记录不确定度。
- 文字位置/重叠为几何估计（Arial/DejaVu 字宽近似），对旋转文本与极端字体回退可能不精确。
- 不修改画布尺寸、元素 id 集合或文字元素数量。
- 标准卡片竖线只按 `card.two_theta` 对齐横坐标，保持原竖线高度、颜色与数量。
