---
name: publication-export-preflight
description: "S06 科研绘图规范导出与文件检查：读取要求 JSON，调用 make_figure()，按要求导出 TIFF/PDF/EPS，逐项实测格式、物理尺寸、DPI、颜色模式、压缩、字体嵌入或转曲、透明度、最小线宽和文件大小，并写出 preflight.json 与 result.json。"
version: 2.0.0
license: MIT
tags:
  - scientific-figures
  - publication-export
  - preflight
  - bohrium-product-2026-12
triggers:
  - 按期刊要求把 matplotlib 图稿导出为 TIFF、PDF 或 EPS 并生成 preflight.json
  - 检查科研图的物理尺寸、DPI、颜色模式、压缩、字体嵌入/转曲、透明度和最小线宽
  - 需要可复现的导出、真实文件复核和 output_contract 自检
inputs:
  - 要求.json（12 个字段：journal、file_name、format、width_mm、max_height_mm、dpi、color_mode、compression、transparency_allowed、fonts、min_line_width_pt、max_file_size_mb）
  - 提供 make_figure() 且返回 matplotlib Figure 的作图脚本
outputs:
  - <要求.json 的 file_name>（TIFF/PDF/EPS）
  - preflight.json（实测 required/measured/pass/all_pass）
  - result.json（输出契约、产物哈希、复核证据与自检）
---

# S06 科研绘图规范导出与文件检查

## 何时使用

需要把已有 `make_figure()` 生成的 matplotlib 图稿按指定技术要求导出为 **TIFF、PDF 或 EPS**，
并基于**实际生成的文件**写出可复核的 `preflight.json` 时使用。典型场景：期刊投稿图、
单栏/双栏宽度适配、字体嵌入或全部转曲、禁止半透明、最小线宽、文件大小上限。

明确不处理：不重新设计科研内容、不从数据重新绘图、不补造缺失数据、不把低分辨率位图
用插值或改文件头标签冒充“恢复原生细节”、不调用 Ghostscript/Inkscape 等外部程序。

## 运行入口（评测契约）

评测器直接在包根目录运行：

```bash
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

- 输入：12 字段要求 JSON；含 `make_figure()` 的 Python 脚本（返回 `matplotlib.figure.Figure`）。
- 输出目录必须得到：`file_name` 指定的单页图文件、`preflight.json`、`result.json`。
- 运行环境：Python 3.10+，仅依赖 `matplotlib`、`numpy`、`Pillow`、`pymupdf`（`pypdf` 可选作二次复核）。
- 单案例限时 120 秒，无外网。脚本在 Windows 非 ASCII 临时目录下会自动改用 ASCII 临时目录，
  避免 Matplotlib 的 TrueType→Type42 辅助程序打不开路径。

## 输入字段与默认处理

| 字段 | 处理 |
|---|---|
| `file_name` | 原样作为输出文件名（去掉路径部分），实际格式由 `format` 决定 |
| `format` | `TIFF` / `PDF` / `EPS`；实际文件魔数与 `format` 一致且仅单页 |
| `width_mm` | 目标宽度；实测误差必须 ≤ ±0.5 mm |
| `max_height_mm` | 高度上限；优先保持原图纵横比，超高时压到上限并重新排版 |
| `dpi` | TIFF 按该 DPI 真实渲染并写 DPI 标签；PDF/EPS 内嵌位图按该 DPI 重采样/嵌入 |
| `color_mode` | 仅 TIFF：`RGB` / `CMYK` / `Grayscale` |
| `compression` | 仅 TIFF：`LZW` 或 `null`；`LZW` 时写出 TIFF 压缩标签 5 |
| `transparency_allowed` | `false` 时所有 RGBA 颜色与 RGBA 图像按 `c_out = alpha*c + (1-alpha)*1.0` 拼合到白底，并清除 alpha/软蒙版 |
| `fonts` | 仅 PDF/EPS：`embed`（TrueType/Type42，非 Type 3，文字可提取）或 `outline`（全部文字转矢量路径，无字体、无可提取文字） |
| `min_line_width_pt` | 仅 PDF/EPS：每条描边线宽不得小于该值 |
| `max_file_size_mb` | 按 `1 MB = 1024 × 1024` 字节计算上限 |

## 工作流

1. **读要求并建清单**：读取要求 JSON，核对 12 个字段与类型，确定 `file_name`、`format`、
   目标宽度、高度上限、DPI、颜色/压缩/透明度/字体/线宽/大小限制。把原始要求对象原样保留为
   `result.json` 的 `output_contract`。
2. **加载图稿**：设置 `Agg` 后端，导入作图脚本并调用 `make_figure()`；没有 `make_figure()`
   或返回非 Figure 时如实报错并退出 1，不生成假图。
3. **尺寸与排版**：读取原图物理尺寸，目标宽度 `width_mm`，高度按原纵横比计算并受
   `max_height_mm` 限制；按缩放因子同步缩放字号、线宽、刻度/标记尺寸，再设置新 figsize。
   有 constrained layout 时保留其布局引擎，否则用 tight layout，确保文字不裁边、不溢出。
4. **字形覆盖**：扫描每个 Text 的当前字体 cmap；若缺字形（例如 CJK 或稀有符号），
   从已安装字体中选择覆盖整段文字的字体并只替换该 Text，修复记录写入 `result.json`。
5. **透明度**：`transparency_allowed=false` 时把 Figure/Axes 背景、文字、Line2D、Patch、
   Collection（含 contourf/scatter/errorbar）及 AxesImage/FigureImage 的 RGBA 颜色/像素
   按白底公式拼合，alpha 置 1；保存时 `transparent=False`、`facecolor="white"`。
6. **最小线宽**：`min_line_width_pt` 存在时，对所有可见描边对象取
   `ceil((min_pt + 0.02) * 10)/10` pt（不低于要求，兼容 PostScript 标记模板的 `%.1f` 格式），
   覆盖坐标轴 spine、刻度线、网格、误差棒/端帽、图例框、柱子边框、等高线、contour 与标记描边。
7. **字体模式**：`embed` 设置 `pdf.fonttype=42`、`ps.fonttype=42`、禁用 14 core fonts/AFM；
   `outline` 将 PDF/PS 渲染器的 `draw_text` 切到 Matplotlib 自带 `_draw_text_as_path`，
   文字全部变成填充矢量路径，不做栅格化。EPS `embed` 导出后移除 Matplotlib/PPR 的
   Type 3 回退块，只保留真实 `/FontType 42` 字体资源。
8. **导出**：按 `format` 只导出目标文件：
   - TIFF：按目标 DPI 渲染整页，Pillow 转 `RGB`/`CMYK`/`L`，写 `dpi=(dpi,dpi)` 与 `tiff_lzw`（要求 LZW 时）。
   - PDF：`savefig(format="pdf", dpi=dpi)`，嵌入字体或转曲，写元数据。
   - EPS：`savefig(format="eps", dpi=dpi)`，嵌入 Type42 或转曲。
   若超过大小上限：PDF 用 PyMuPDF 无损重压缩（保持矢量与字体）；TIFF 在 `compression=null`
   时回退 LZW；仍超限则如实失败。
9. **重新打开实测**：用独立读取器读取真实文件，绝不把 `savefig` 成功当作通过：
   - TIFF：Pillow 读取 `mode`、`dpi`、`compression` 标签、像素尺寸、alpha；宽高由像素/DPI 换算。
   - PDF：PyMuPDF 读取页数、页面 mm 尺寸、字体列表与嵌入标志/是否 Type 3、可提取文字、
     位图有效 DPI（像素 / 显示尺寸英寸）、`get_drawings()` 描边线宽、ExtGState `/ca` `/CA`、
     `/SMask`、透明组；再用 pypdf 二次打开核对页数与文字。
   - EPS：解析 `%!PS-Adobe`/EPSF、`%%HiResBoundingBox`、`/FontType`、`glyphshow`/`show`、
     `setlinewidth`、图像块像素与 scale 换算的有效 DPI、alpha 操作符。
10. **写 preflight.json**：顶层固定 `file`、`checks`、`all_pass`。每个检查对象含
    `required`、`measured`、布尔 `pass`；`all_pass` 等于所有检查的与运算。必填键名见下。
11. **写 result.json 并自检**：保留 `output_contract` 原样；记录产物与源文件 sha256、复核读取器、
    逐项实测详情、字形/线宽/压缩修复记录、`uncertainty`、`validation`；`contract_selfcheck`
    核对 12 字段齐全、`file_name` 一致、必填检查键齐全、`all_pass` 与逐项结果一致。

## preflight.json 必填检查

- 所有格式：`format`、`width_mm`、`height_mm`、`file_size_mb`
- `TIFF`：`dpi`、`color_mode`；`compression == "LZW"` 时加 `compression`
- `PDF` / `EPS`：`fonts`、`min_line_width_pt`；PDF（或 EPS）内含位图时加 `dpi`
- `transparency_allowed == false`：`transparency`
- 附加说明项：`page_count`（PDF/EPS）、`pixel_size`（TIFF）、`vector_content`（PDF/EPS）

`measured` 单位：宽度/高度 mm、dpi 为数值、线宽 pt、文件大小 MB、颜色模式为
`RGB`/`CMYK`/`Grayscale`；`file_size_mb` 按 1024×1024 字节换算。

## 修复与失败处理

| 失败 | 检测 | 行为 |
|---|---|---|
| 缺 `make_figure()` 或返回非 Figure | 导入/调用异常 | 写 `status=error` 的 result 与空 checks 的 preflight，退出 1 |
| 字体缺字形 | 字体 cmap 对比 | 换用覆盖该文本的已安装字体，记录 `glyph_fallback` |
| 字体未嵌入/Type 3 | PDF `get_page_fonts`、EPS `/FontType` | embed 用 TrueType/Type42 重导；EPS 去 Type 3 回退块；不能修则 `pass=false` |
| 文字未转曲 | PDF 字体/文字非空、EPS 有字体或 glyphshow | outline 模式重导，不栅格化 |
| 半透明残留 | ExtGState `/ca` `/CA` <1、`/SMask`、透明组、TIFF alpha | 重新按白底拼合；不能修则如实失败 |
| 线宽不足 | PDF `get_drawings()`、EPS `setlinewidth` | 导出前统一抬高并含标记描边/端帽；仍不足则如实失败 |
| 尺寸/DPI 不符 | Pillow/PyMuPDF/eps 解析 | 按目标尺寸/DPI 重导；不改文件头标签冒充 DPI |
| 文件超限 | 实际字节数 | PDF 无损重压缩、TIFF LZW 回退；仍超限则 `pass=false` 并写 `uncertainty` |

只修复导出层（字体、颜色/透明度、线宽、压缩、排版缩放），不改原始数据、不补点、不编造测量。

## 示例与自测

合成示例输入在 `examples/`（要求 JSON 与 `synthetic_challenge_figure.py`，均为文本文件，不是官方答案）：

```bash
python -X utf8 export_artwork.py examples/requirements_pdf_embed.json examples/synthetic_challenge_figure.py /tmp/out_pdf
python -X utf8 export_artwork.py examples/requirements_tiff.json examples/synthetic_challenge_figure.py /tmp/out_tiff
python -X utf8 export_artwork.py examples/requirements_eps_outline.json examples/synthetic_challenge_figure.py /tmp/out_eps
python -X utf8 scripts/selftest_export.py
```

`scripts/selftest_export.py` 在临时目录运行合成样例，检查五种主格式、透明度白底拼合、
高度上限、0.8 pt 线宽下限、TIFF 灰度/CMYK 与缺 `make_figure()` 的诚实失败。旧版多格式
（SVG/PDF/TIFF/EPS/PNG）流水线脚本与自测仍保留在 `scripts/`，可用 `python -X utf8 scripts/selftest.py` 验证。

## 依赖与边界

Python 3.10+；matplotlib、numpy、Pillow、PyMuPDF；pypdf 仅作 PDF 二次打开证据。EPS 由
Matplotlib PS 后端直接生成，不需要 Ghostscript。已知限制：EPS 不支持真正的半透明，
`transparency_allowed=true` 时只有 PDF 保留 alpha；TIFF 以 8-bit RGB/CMYK/Grayscale 为主；
EPS 内嵌位图按目标 DPI 重采样，若源位图本身不足，不声称恢复了原生细节；若字体/线宽/大小
确实无法满足，preflight 会如实给出 `pass=false` 与 `uncertainty`。
