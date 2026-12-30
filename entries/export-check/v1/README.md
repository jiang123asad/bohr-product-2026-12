# 科研绘图规范导出与文件检查（challenge-aa714625）

按技术要求 JSON 把 `make_figure()` 返回的 matplotlib Figure 导出为 TIFF、PDF 或 EPS，并重新打开实际文件，逐项实测格式、物理尺寸、DPI、颜色模式、压缩、字体嵌入/转曲、透明度、最小线宽和文件大小，写出 `preflight.json` 与 `result.json`。

## 目录

```text
.
├── SKILL.md                    # Skill 入口（name/description frontmatter + 工作流）
├── SUBMISSION.md               # 好任务 / 好作品 / 好效果
├── README.md                   # 本文件：调用、输入输出、规则、限制与复现
├── export_artwork.py           # 评测入口：export_artwork.py <要求.json> <作图脚本.py> <输出目录>
├── examples/
│   ├── synthetic_challenge_figure.py   # 合成图稿（透明/细线/RGBA inset/希腊字母）
│   ├── requirements_tiff.json
│   ├── requirements_pdf_embed.json
│   ├── requirements_pdf_outline.json
│   ├── requirements_eps_embed.json
│   ├── requirements_eps_outline.json
│   └── case.json               # 旧版多格式流水线的合成输入
├── references/
│   ├── export-checklist.md     # 逐项检查清单：命名/尺寸/DPI/颜色/字体/透明度/线宽/大小/自检
│   ├── method.md               # 方法与判定规则说明
│   ├── output-contract.md      # preflight.json 与 result.json 字段契约
│   └── failure-modes.md        # 失败检测、修复边界与诚实降级
└── scripts/
    ├── selftest_export.py      # 新版导出入口的合端到端自测
    ├── figure_source.py        # 旧版合成图稿
    ├── run.py / export_figure.py / validate.py / selftest.py
    └── figurekit.py            # 旧版 SVG/多格式工具（保留，不影响 export_artwork.py）
```

## 快速开始

评测契约（包根目录直接运行）：

```bash
python -X utf8 export_artwork.py examples/requirements_pdf_embed.json examples/synthetic_challenge_figure.py /tmp/out_pdf
python -X utf8 export_artwork.py examples/requirements_tiff.json examples/synthetic_challenge_figure.py /tmp/out_tiff
python -X utf8 export_artwork.py examples/requirements_eps_outline.json examples/synthetic_challenge_figure.py /tmp/out_eps
python -X utf8 scripts/selftest_export.py
```

旧版多格式（SVG/PDF/TIFF/EPS/PNG）流水线：

```bash
python -X utf8 scripts/selftest.py
```

## 输入

`export_artwork.py` 的位置参数固定为三个：

1. `<要求.json>`：12 个字段——`journal`、`file_name`、`format`（TIFF/PDF/EPS）、`width_mm`、`max_height_mm`、`dpi`（300–1200）、`color_mode`（TIFF：RGB/CMYK/Grayscale）、`compression`（TIFF：LZW/null）、`transparency_allowed`、`fonts`（PDF/EPS：embed/outline）、`min_line_width_pt`（PDF/EPS）、`max_file_size_mb`。
2. `<作图脚本.py>`：定义 `make_figure()` 并返回 `matplotlib.figure.Figure`；脚本可含数据、inset、误差棒、等高线、图例等任意内容。
3. `<输出目录>`：不存在会自动创建。

要求 JSON 允许 UTF-8 BOM；`format`/`fonts`/`color_mode` 大小写不敏感；缺失 `file_name` 时退回 `figure.<format>`。不读取作图脚本之外的任何外部数据。

## 输出

- `<file_name>`：唯一图文件，实际格式由 `format` 决定，单页，名字与 `file_name` 完全一致。
- `preflight.json`：`{"file": ..., "checks": {...}, "all_pass": bool}`；每个检查含 `required`、`measured`、布尔 `pass`。必填键：
  - 所有格式：`format`、`width_mm`、`height_mm`、`file_size_mb`
  - TIFF：`dpi`、`color_mode`，`compression=="LZW"` 时加 `compression`
  - PDF/EPS：`fonts`、`min_line_width_pt`；内含位图时加 `dpi`
  - `transparency_allowed==false`：`transparency`
  - 附加来源证据：`page_count`（PDF/EPS）、`pixel_size`（TIFF）、`vector_content`（PDF/EPS）
- `result.json`：`case_id`、`challenge_id=challenge-aa714625`、`skill_version`、`status`、`summary`、`output_contract`（原样复制要求 JSON）、`requirements`、`artifacts`（size/sha256）、`sources`、`issues_summary`、`preflight_checks`、`preflight_details`、`reopen_readers`、`contract_selfcheck`、`uncertainty`、`missing`、`change_records`、`validation`。

## 各格式导出与复核规则

### 通用尺寸与排版

- 目标宽度 `width_mm`；高度按原图纵横比计算，不超过 `max_height_mm`，超过时高度取上限、宽度仍严格达标。
- 按 `min(目标宽/原宽, 目标高/原高)` 同步缩放所有字号、线宽、刻度长度、标记尺寸与间距；缩放后设置新 figsize。保留 constrained layout；否则执行 tight layout，保证文字不出页面。
- 导出前用字体 cmap 检查每个 Text，缺字形时换用覆盖整段文字的已安装字体并记录到 `result.json.preparation.glyph_fallback`。

### TIFF

- 按 `dpi` 用 Agg 真实渲染整页 PNG，再由 Pillow 转目标模式：`RGB`→`RGB`、`CMYK`→`CMYK`、`Grayscale`→`L`；有 alpha 时按白底拼合。
- 保存 `dpi=(dpi,dpi)`；`compression=="LZW"` 用 `tiff_lzw`；`null` 默认不压缩，若超大小上限无损回退 LZW。
- 复核：Pillow 读 mode、dpi、compression 标签 259、像素尺寸与 alpha；`width_mm = px / dpi × 25.4`。

### PDF

- `fonts=="embed"`：`pdf.fonttype=42`，禁用 14 core fonts；字体为 Type0/CID TrueType，非 Type 3，文字可提取。
- `fonts=="outline"`：把 `RendererPdf.draw_text` 切到 `RendererBase._draw_text_as_path`，全部文字以填充矢量路径绘制；无字体、无提取文字、不栅格化。
- `transparency_allowed==false`：导出前拼合所有 RGBA 颜色/图像；复核扫描全部 xref，确保无 `/ca` `/CA` <1、无 `/SMask`、无透明组，`get_drawings()` 的 opacity 为 1。
- `min_line_width_pt`：导出前把每条可见描边（含刻度、端帽、标记、图例框、柱边、等高线、hatch）抬到 `ceil((min_pt+0.02)*10)/10` pt；复核 `get_drawings()` 最小 `width`。
- 内嵌位图：复核每张图 `width,height,transform`，有效 DPI ≥ 要求值；有图像时才写 `dpi` 检查项。
- 超大小上限：PyMuPDF 无损重压缩 `save(garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True)`。
- 复核后再用 pypdf 打开一次核对页数与文字（记录在 `reopen_readers` 与 `preflight_details.pypdf_reopen`）。

### EPS

- `fonts=="embed"`：`ps.fonttype=42`，嵌入 TrueType（Type 42）；导出后移除 Matplotlib/PPR 字体资源里的 Type 3 回退条件块（仅在没有 TrueType 光栅器的旧解释器上运行），确保真实 `/FontType 42` 是唯一字体类型。
- `fonts=="outline"`：把 `RendererPS.draw_text` 切到 `_draw_text_as_path`，无字体、无 `glyphshow`/`show`。
- 复核：`%!PS-Adobe-3.0 EPSF-3.0`、`%%HiResBoundingBox` 换算 mm、`/FontType` 集合、`glyphshow`/`show` 计数、`setlinewidth` 最小值、图像块 `sx sy scale` 与 `W H` 换算有效 DPI、alpha 操作符。

## 状态与失败处理

- 成功导出且全部检查通过：`status="ok"`，`preflight.all_pass=true`，退出码 0。
- 文件已导出但有检查未通过：`status="partial"`，`all_pass=false`，失败项写入 `uncertainty`，退出码 0（文件仍可供评测）。
- 缺 `make_figure()`、脚本错误、无法导出：`status="error"`，写可解析的 `result.json` 与空 checks 的 `preflight.json`，退出码 1。
- 不伪造文件、不改 DPI 标签冒充、不把插值说成原生高分辨率、不声称未运行的外部软件兼容性。

## 依赖与限制

- Python 3.10+；matplotlib、numpy、Pillow、PyMuPDF；pypdf 可选（仅二次打开证据）。不调用 Ghostscript/Inkscape。
- Windows 下默认临时目录含非 ASCII 时，脚本自动切到 ASCII 临时目录（如 `C:\Temp`）以兼容 Matplotlib TrueType→Type42 辅助程序。
- EPS 格式本身不支持半透明，`transparency_allowed=true` 时只有 PDF 保留 alpha；TIFF 以 8-bit RGB/CMYK/Grayscale 为主。
- 字形回退依赖系统已安装字体；没有可用字体时缺字会保留并在 `glyph_fallback` 中为空，不声称已修复。
- 旧版 `scripts/run.py` 系列用于 SVG/PDF/TIFF/EPS/PNG 多格式输出与 SVG 比较，不参与 `export_artwork.py` 的评测路径；单独运行 `scripts/selftest.py` 验证其仍可用。
