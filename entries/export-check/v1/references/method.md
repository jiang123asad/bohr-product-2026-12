# 方法与判定规则：S06 科研绘图规范导出与文件检查

## 目标

输入要求 JSON 与含 `make_figure()` 的作图脚本，输出指定名字的 TIFF/PDF/EPS 单页图文件，并用重新打开后的实测数据生成 `preflight.json` 与 `result.json`。

## 输入归一化

- 读取 UTF-8（兼容 BOM）要求 JSON，保留原始对象为 `output_contract`。
- 12 字段：`journal`、`file_name`、`format`、`width_mm`、`max_height_mm`、`dpi`、`color_mode`、`compression`、`transparency_allowed`、`fonts`、`min_line_width_pt`、`max_file_size_mb`。
- `format` 规范为 TIFF/PDF/EPS（允许大小写与 TIF）；`color_mode` 规范为 RGB/CMYK/Grayscale；`compression` 规范为 LZW 或 null；`fonts` 规范为 embed/outline；`file_name` 只取 basename。

## 尺寸与排版

1. 原图物理宽高为 `w0,h0`（`fig.get_size_inches()×25.4`）。
2. 目标宽度 `W=width_mm`；自然高度 `H_nat=W×h0/w0`；若 `H_nat>max_height_mm`（或距上限不足 0.5 mm），取 `H=max(0.1, max_height_mm-0.4)`，用 0.4 mm 余量吸收 EPS `%%BoundingBox` 整点向上取整的误差，保证粗读 bbox 也不超过上限；否则 `H=H_nat`。
3. 缩放因子 `s=min(W/w0, H/h0)`；同步缩放所有 Text 字号、Line2D 线宽/标记/虚线、Patch 线宽/箭头尺度、Collection 线宽/尺寸、刻度长度与线宽、labelpad/titlepad。
4. `fig.set_size_inches(W/25.4, H/25.4, forward=True)`；若 Figure 已有 constrained layout 则保留，否则执行 `fig.tight_layout(pad=0.25)`；重新 draw 后收集文本。
5. 导出页尺寸等于 figsize：PDF 页面 rect、EPS BoundingBox、TIFF 像素/DPI 三者与目标一致。

## 字形覆盖

调用 `repair_missing_glyphs(fig)`：对每个可见 Text，按当前 `FontProperties` 找到字体文件，用 `FT2Font.get_charmap()` 判断是否有缺字（跳过含 `$`/`\` 的数学文本）；若有缺字，遍历已安装字体，优先 Noto/DejaVu/Arial Unicode/Microsoft YaHei/SimHei/Segoe UI Symbol，选择能覆盖该文本全部字符的字体文件并设置到该 Text；修复记录写入 `result.json.preparation.glyph_fallback`。找不到可用字体时不删除文字，也不虚报已修复。

## 透明度拼合

当 `transparency_allowed=false`：

- 对任意 RGBA 颜色 `(r,g,b,a)` 取 `c_out = a*c + (1-a)*1.0`，alpha 置 1。
- 覆盖对象：Figure/Axes 背景、Text 颜色、Line2D（线/标记填充/标记边）、Patch（填充/边）、Collection（face/edge，先 draw 解析 colormap/array，冻结后 `set_array(None)`）、AxesImage/FigureImage（RGBA 或灰度+alpha 像素按同一公式合成 RGB）。
- 保存时 `transparent=False`、`facecolor="white"`。
- 复核：PDF 扫描所有 xref 的 `/ca`、`/CA`、`/SMask`、`/S /Transparency` 以及 `get_drawings()` 的 opacity；EPS 扫描 alpha 操作符；TIFF 检查 mode/额外样本。

## 最小线宽

当 `min_line_width_pt` 存在（PDF/EPS）：

- 目标线宽 `lw = ceil((min_pt + 0.02)×10)/10`，且不小于 `min_pt×1.02`；该取整保证 PostScript 标记模板 `%.1f setlinewidth` 舍入后仍不低于要求。
- 对所有可见描边：Line2D 线宽；Line2D 标记的 `markeredgewidth` 与 `linewidth`（误差棒端帽与刻度是标记）；Patch 有可见 edge 时的线宽；Collection 有可见 edge 时的 linewidths；spine、gridline、tick line 显式补查；`rcParams["hatch.linewidth"]`。
- 复核：PDF `get_drawings()` 中 `type` 含 `s` 的 `width` 最小值；EPS `setlinewidth` 数值最小值；无描边时按空真通过并在 result 说明。

## 字体模式

- `embed`：`pdf.fonttype=42`、`ps.fonttype=42`、`pdf.use14corefonts=False`、`ps.useafm=False`；PDF 得到 Type0/CID TrueType 嵌入字体且可提取文字；EPS 得到 `/FontType 42` 字体资源。导出 EPS 后调用 `strip_eps_type3_fallback` 移除 Matplotlib/PPR 的条件回退块（其中含 `/FontType 3 def`，仅在无 TrueType 光栅器的旧解释器上运行），保留真实 Type 42 字体与 `definefont`。
- `outline`：保存 PDF/EPS 前把 `RendererPdf.draw_text` 与 `RendererPS.draw_text` 替换为调用 `RendererBase._draw_text_as_path` 的包装，文字以填充路径绘制；PDF `get_page_fonts()` 为空、`get_text()` 为空；EPS 无 `/FontType`、无 `glyphshow`/`show`，只有路径填充。
- 评测进程内多次调用时，`embed` 模式恢复原始 `draw_text`。

## 颜色与压缩（TIFF）

- 目标 DPI 用 Agg 渲染整页 PNG（`savefig(format="png", dpi=dpi, facecolor="white", transparent=False)`）。
- Pillow 加载：`RGB` 模式若有 alpha 先白底拼合再转 RGB；`CMYK` 转 CMYK；`Grayscale` 转 L；再按 `dpi=(dpi,dpi)` 保存 TIFF。
- `compression=="LZW"` 保存 `tiff_lzw`；`null` 默认不压缩，若超大小上限改用 LZW 并在 change_records 说明。
- 复核：Pillow mode、dpi、标签 259、像素尺寸、alpha。

## 文件大小

- 计算 `bytes / 1048576`。
- 超限修复：PDF 用 PyMuPDF 无损重压缩；TIFF 在压缩未指定时回退 LZW；EPS 仅能去回退块/子集字体；修复后重新打开重新测量，仍超限则 `pass=false`。

## 判定与状态

- `preflight.json`：`file`、`checks`、`all_pass`；每项 `required/measured/pass`；`all_pass = all(pass)`。
- 必填键：通用 `format/width_mm/height_mm/file_size_mb`；TIFF `dpi/color_mode`（LZW 时 `compression`）；PDF/EPS `fonts/min_line_width_pt`（有位图时 `dpi`）；`transparency_allowed=false` 时 `transparency`。
- 附加项：`page_count`（PDF/EPS）、`pixel_size`（TIFF）、`vector_content`（PDF/EPS）。
- 状态：全部通过 `ok`；已产出但有 fail `partial`；输入/导出不可用 `error`（退出 1）。
- 所有数值均来自重新打开文件；`result.json` 记录 `reopen_readers`、`preflight_details`、`contract_selfcheck`、修复与不确定性。
