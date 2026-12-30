# 导出文件逐项检查清单（TIFF / PDF / EPS）

本清单对应 `export_artwork.py` 的导出与复核步骤。每条检查都必须在**实际写出的文件**上读取，
不能只看 `savefig` 是否抛异常。测量结果写入 `preflight.json`，详细依据写入 `result.json`
的 `preflight_details`、`reopen_readers` 与 `contract_selfcheck`。

## 0. 输入与命名

- [ ] 读取要求 JSON，12 个字段齐全且类型正确；原样复制到 `result.json.output_contract`。
- [ ] `file_name` 即输出文件名（仅取 basename）；输出目录内实际存在同名文件。
- [ ] 实际格式魔数与 `format` 一致：PDF 以 `%PDF-` 开头；EPS 以 `%!PS-Adobe` 开头；
      TIFF 以 `II*\0` 或 `MM\0*` 开头。只输出要求的这一种图文件，不静默改成别的格式。
- [ ] 单页：PDF `page_count == 1`；EPS 只有一个页面；TIFF 单帧。

## 1. 物理尺寸与版面完整性

- [ ] `width_mm`：PDF 用页面 MediaBox 宽（pt/72×25.4）；TIFF 用像素宽 / DPI×25.4；
      EPS 用 `%%HiResBoundingBox`（缺失时退回 `%%BoundingBox`）宽×25.4/72。误差 ≤ ±0.5 mm。
- [ ] `height_mm`：同法实测，必须 ≤ `max_height_mm`（浮点误差留 0.05 mm 余量）。
- [ ] 原纵横比：目标高度 = `width_mm × 原高/原宽`；若超过上限（或距上限不足 0.5 mm），高度取上限减 0.4 mm 以吸收 EPS BoundingBox 整点取整误差，宽度仍严格达标。
- [ ] 排版：按目标尺寸/原尺寸同步缩放字号、线宽、刻度与标记尺寸；有 constrained layout 时保留，
      否则执行 tight layout，确保标题、轴标签、刻度、图例、面板编号不出页面、不互相遮挡。
- [ ] 导出后再渲染预览检查边缘（可选证据）：记录是否发现裁边；有则调整 pad 后重导。

## 2. DPI 与位图属性

- [ ] TIFF：按 `dpi` 真实渲染整页（`savefig(dpi=dpi)`），像素宽 ≈ `width_mm/25.4×dpi`；
      写入 X/Y Resolution 标签，Pillow 读回 `dpi` 与要求一致（±0.5）。不得只改标签。
- [ ] PDF：读取每张内嵌图的像素宽高与页面显示尺寸（`transform` 或 `bbox`，单位 pt），
      有效 DPI = min(像素宽/(显示宽 pt/72), 像素高/(显示高 pt/72))，应 ≥ 要求值（容差 0.5）。
      PDF 内含位图时才必填 `dpi` 检查项。
- [ ] EPS：解析图像块 `sx sy scale` 与 `W H` 像素尺寸，按 72 pt/in 换算有效 DPI；有图像时
      在 preflight 中写 `dpi`。不做“插值放大后声称恢复原生细节”的结论；若源位图不足，
      测量仍按嵌入文件的实际像素/显示尺寸报告。
- [ ] 矢量内容保持矢量：PDF/EPS 中坐标轴、曲线、文字（embed 为字体，outline 为路径）不得
      被整页栅格化；记录路径/填充数与内嵌图数（`vector_content` 附加检查）。

## 3. 颜色模式与压缩（TIFF）

- [ ] `RGB`：Pillow `mode == "RGB"`，无 alpha 通道。
- [ ] `CMYK`：Pillow `mode == "CMYK"`；由 RGB 图像显式转换，不伪造 ICC。
- [ ] `Grayscale`：Pillow `mode == "L"`（preflight 记为 `"Grayscale"`）。
- [ ] `compression == "LZW"`：保存 `compression="tiff_lzw"`，读 TIFF 标签 259 == 5；
      preflight 必填 `compression` 项。`compression == null` 时不强制该项，但若超大小上限
      可无损改用 LZW 并在 change_records 说明。
- [ ] 文件内不得有 alpha/额外样本；`transparency_allowed=false` 时必填 `transparency`。

## 4. 字体（PDF / EPS）

- [ ] `fonts == "embed"`：
  - PDF：`page.get_fonts(full=True)` 非空；每个字体 `ext` 不是 `n/a`/空；字体类型不得是
    `Type3`；`page.get_text()` 非空且能找回标题/轴标签/图例等文字。
  - EPS：实际字体资源为 `/FontType 42 def`（TrueType）或 Type 1，不得有真实 Type 3；
    有 `glyphshow`/`show` 文本操作。Matplotlib/PPR Type 42 字体内置的 Type 3 回退块会被
    移除，避免被误判为 Type 3。
- [ ] `fonts == "outline"`：
  - PDF：`get_page_fonts()` 为空；`get_text().strip()` 为空；页面仍有矢量路径（含文字轮廓）。
  - EPS：无 `/FontType` 字体定义、无 `glyphshow`/`show`；有 `fill` 等路径填充操作。
- [ ] 字形覆盖：导出前用字体 cmap 检查每个 Text；缺字时换用覆盖该文本的已安装字体并记录
      `glyph_fallback`；仍缺字则在 result 中记录，不谎称文字完整。

## 5. 透明度

- [ ] `transparency_allowed == false`：
  - 导出前把 Figure/Axes 背景、Text、Line2D、Patch、Collection、AxesImage/FigureImage 的
    RGBA 颜色/像素按 `c_out = alpha*c + (1-alpha)*1.0` 拼合到白底，alpha 置 1。
  - PDF：扫描所有 xref 对象，ExtGState `/ca`、`/CA` 均 ≥ 0.999；无 `/SMask`（`/None` 除外）、
    无 `/S /Transparency` 透明组；`get_drawings()` 的 fill/stroke_opacity 均 ≥ 0.999。
  - EPS：无 alpha/opacity 操作符。
  - TIFF：mode 无 alpha，额外样本 tags 无 alpha。
  - preflight 必填 `transparency`，measured 为 `"none"` 才 pass。
- [ ] `transparency_allowed == true`：PDF 保留原有 alpha（不强制拼合）；EPS 受 PostScript
  限制会按不透明绘制，这是格式边界，不声称 EPS 保留了半透明。

## 6. 最小线宽（PDF / EPS）

- [ ] 导出前对每个可见描边对象取 `max(原线宽, ceil((min_pt+0.02)*10)/10)` pt：
  spine、刻度线、网格线、误差棒主线与端帽、图例框、柱子边框、等高线/contour、标记描边、
  hatch 线宽（`rcParams["hatch.linewidth"]`）。文字填充不算描边。
- [ ] PDF：`page.get_drawings()` 中所有 `type` 含 `s` 的路径 `width` 最小值 ≥ 要求值 - 0.002。
- [ ] EPS：解析所有 `<num> setlinewidth` 取最小值 ≥ 要求值 - 0.002；无描边路径时按空真处理
      并在 result 中说明。
- [ ] preflight 必填 `min_line_width_pt`，measured 为实测最小线宽（pt）。

## 7. 文件大小

- [ ] measured = 实际字节数 / (1024×1024)，保留 4 位小数；pass 条件 `bytes ≤ max_mb×1048576`。
- [ ] 超限修复：PDF 用 PyMuPDF `save(garbage=4, deflate=True, deflate_images=True,
      deflate_fonts=True, clean=True)` 无损重压缩；TIFF 在压缩未指定时尝试 LZW；
      EPS 仅能靠去回退块/子集字体，无法满足则如实 `pass=false`。
- [ ] 修复后重新打开文件重新测量，不复用修复前数值。

## 8. output_contract 字段自检（result.json）

- [ ] `output_contract` 与输入要求 JSON 完全一致（12 个键与值不变）。
- [ ] `contract_selfcheck.required_fields` 逐字段列出 present/type，`all_fields_present` 为真。
- [ ] `contract_selfcheck.file_name_matches`：实际输出 basename == `file_name`。
- [ ] `required_check_keys` 按格式与 `transparency_allowed`/`compression` 推导；
      `missing_required_checks` 为空。
- [ ] `all_pass_matches_checks`：preflight `all_pass` 与所有 `checks[*].pass` 的与运算一致。
- [ ] `artifacts` 只列真实存在的文件，含 bytes 与 sha256；写完重新打开 result.json 可解析。
- [ ] `validation.ok` 与 preflight 通过状态、错误列表一致；失败项同步写入 `uncertainty`。

## 9. 重新打开复核清单（每次导出后固定执行）

1. 重新打开目标文件：TIFF 用 Pillow `load()`；PDF 用 PyMuPDF 打开并读取页面/字体/文字/绘图/
   图像/透明对象，再用 pypdf 二次打开页数与提取文字；EPS 以 latin-1 读全文解析。
2. 按格式生成必填 `checks`：`format`、`width_mm`、`height_mm`、`file_size_mb`；TIFF 加
   `dpi`、`color_mode`、（LZW 时）`compression`；PDF/EPS 加 `fonts`、`min_line_width_pt`
   （有位图时加 `dpi`）；`transparency_allowed=false` 加 `transparency`。
3. 每个检查对象只写 `required`、`measured`、布尔 `pass`；顶层写 `file`、`checks`、`all_pass`。
4. 断言 `all_pass == all(c["pass"] for c in checks.values())`。
5. 记录复核读取器列表（如 `["PyMuPDF", "pypdf"]`）与详细测量到 `result.json`。
6. 任何读取失败都不得写成通过；如实 `pass=false` 并说明原因。

## 10. 合成示例与复现命令

合成输入（均标注 `SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER`）：

- `examples/synthetic_challenge_figure.py`：含半透明曲线/散点/RGBA inset、细线、误差棒、图例框、
  希腊字母与数学符号、旋转 y 标签。
- `examples/requirements_tiff.json`、`requirements_pdf_embed.json`、
  `requirements_pdf_outline.json`、`requirements_eps_embed.json`、`requirements_eps_outline.json`。

```bash
python -X utf8 export_artwork.py examples/requirements_tiff.json examples/synthetic_challenge_figure.py /tmp/out_tiff
python -X utf8 export_artwork.py examples/requirements_pdf_embed.json examples/synthetic_challenge_figure.py /tmp/out_pdf_embed
python -X utf8 export_artwork.py examples/requirements_pdf_outline.json examples/synthetic_challenge_figure.py /tmp/out_pdf_outline
python -X utf8 export_artwork.py examples/requirements_eps_embed.json examples/synthetic_challenge_figure.py /tmp/out_eps_embed
python -X utf8 export_artwork.py examples/requirements_eps_outline.json examples/synthetic_challenge_figure.py /tmp/out_eps_outline
python -X utf8 scripts/selftest_export.py
python -X utf8 scripts/selftest.py          # 旧版多格式流水线自测
```

查看结果：`/tmp/out_*/preflight.json`（必填检查与 all_pass）、`/tmp/out_*/result.json`
（output_contract 自检、打开复核记录与修复记录）。
