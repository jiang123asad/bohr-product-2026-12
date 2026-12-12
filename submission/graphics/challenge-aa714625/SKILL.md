---
name: publication-export-preflight
description: "S06 出版级导出与预检：需要把图导出为 SVG/PDF/TIFF/EPS/PNG，检查字体嵌入、DPI、色彩空间、SVG 合法性、PNG/SVG 一致性和元数据。"
version: 1.0.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - 需要把图导出为 SVG/PDF/TIFF/EPS/PNG，检查字体嵌入、DPI、色彩空间、SVG 合法性、PNG/SVG 一致性和元数据。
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

# S06 出版级导出与预检

## 何时使用

需要把图导出为 SVG/PDF/TIFF/EPS/PNG，检查字体嵌入、DPI、色彩空间、SVG 合法性、PNG/SVG 一致性和元数据。

## 输入

含 `make_figure()` 的 Python 文件，或输入 SVG；可选标题/作者/关键词/DPI/宽度。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```

任务专用入口：`scripts/export_figure.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.pdf`、`figure.tiff`、`figure.eps`（若支持）、`figure.png`、`preflight.json`、`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 导出设置
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 导出设置
- 同一 `Figure` 对象导出全部格式：`svg.fonttype='none'`（文本可编辑）、`pdf.fonttype=42`（TrueType 嵌入）、`ps.fonttype=3`（EPS Type3 资源字体）。
- PDF 写入 Title/Author/Subject/Keywords/Creator；PNG 写 Title；TIFF 300 dpi、LZW、RGB。
- 宽度从 figure 实际英寸换算，保证各格式物理尺寸一致。

### 真实预检（不是“写成功即通过”）
- SVG：ElementTree 解析；检查根元素、text 数量、外部 href、字体声明、viewBox、物理宽度。
- PDF：PyMuPDF 打开；页数、页面 mm 尺寸、`get_page_fonts` 嵌入标志、文本、图像有效 DPI、RGB 分量、Title 元数据。
- TIFF：Pillow 打开；mode 必须 RGB、DPI≥299、像素宽=mm/25.4×dpi、压缩非 raw、无 alpha。
- EPS：`%!PS-Adobe` 头、BoundingBox、RGB `setrgbcolor`、`/FontType` 或资源字体。
- PNG：可读、非空、像素宽与 DPI 一致。
- 一致性：用最终 SVG 重渲染 PNG，与直接导出的 PNG 比较 mean|Δ|/255（阈值 6），记录 p99。
- 命名：统一 `figure.<ext>`。

### 状态
- 全部检查 pass 且 5 种格式存在：`status=ok`。
- 有 warn/fail 或 EPS 不可用：`status=partial`，逐条写入 `preflight.json` 与 `uncertainty`。

## 修复规则

- 字体未嵌入：改用 TrueType/Type3 重新导出。
- TIFF RGBA：显式转 RGB 后按原 DPI/LZW 重存。
- 元数据缺失：导出时写入，预检再次读取确认。
- EPS 导出失败：不伪造 EPS，保留其他格式并标 partial。
- SVG 输入没有矢量转 EPS 路径：明确报告 EPS 不可用。

## 失败处理

- 源文件无 `make_figure()`：`status=error`，退出 1。
- 核心格式（SVG/PDF/TIFF/PNG）缺失：`status=error`。
- 预检 fail：`status=partial`，`validate.py` 退出 1。
- EPS 不可用：`status=partial`，不生成空文件。

## 边界与限制

TIFF 以 RGB 8-bit 为主，不输出 CMYK/16-bit；EPS 字体为 Type3，某些期刊要求 Type1/TrueType 时需外部转换；PNG/SVG 对比会受文字抗锯齿影响，mean 阈值不等于像素级完全一致。

## 依赖

Python 3.10+；matplotlib、Pillow、PyMuPDF。EPS 由 matplotlib PS 后端生成，不需要 Ghostscript 写文件。

## 合成示例

`scripts/figure_source.py` 的 `make_figure()`：160×105 mm、双曲线、图例、面板编号、640×480 栅格 inset。自测导出 5 种格式，32 项预检 0 fail/0 warn；PDF 160×105 mm、2 个嵌入字体、Title 正确；TIFF 1889×1240 RGB 300 dpi LZW；EPS 为 Adobe EPSF + Type3；SVG/PNG mean|Δ|=3.75/255。SVG 输入路线缺 EPS 时 partial，坏源文件 error。`SELF-TEST PASS`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
