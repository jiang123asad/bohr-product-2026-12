---
name: fluorescence-panel-scalebar
description: "S03 荧光多通道面板与比例尺：荧光 TIFF/OME 图需要拼多通道面板，统一亮度/对比度/LUT，添加面板编号和物理比例尺。"
version: 1.0.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - 荧光 TIFF/OME 图需要拼多通道面板，统一亮度/对比度/LUT，添加面板编号和物理比例尺。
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

# S03 荧光多通道面板与比例尺

## 何时使用

荧光 TIFF/OME 图需要拼多通道面板，统一亮度/对比度/LUT，添加面板编号和物理比例尺。

## 输入

多页 TIFF/PNG、面板目录或 `panels` 列表 + JSON/OME 元数据（通道名、颜色、显示范围、像素尺寸、比例尺）。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```

任务专用入口：`scripts/render_panels.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.png`、`panel_report.json`、`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 图像与元数据
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 图像与元数据
- 多页 TIFF：页数等于通道数时按通道堆叠；`layout=panels` 或显式 `panels` 列表时按面板拆分。
- 目录输入：每个图像文件一个面板，按文件名排序。
- OME-XML 从 TIFF ImageDescription 读取 `PhysicalSizeX`、通道 Name/Color；nm/mm 自动换算到 µm。
- 元数据兼容 `channels/channel`、`color/lut/hex`、`display_range/display_min/max`、`pixel_size_um/physical_size_x`、`scale_bar_um`。

### 共享显示范围
- 每个通道在所有面板上只用一个范围；元数据给定时用元数据，否则用所有面板合并像素的 0.5–99.5 百分位。
- 每面板的 `display_ranges` 覆盖若与共享范围不同，忽略并记录 `display_conflicts`。
- gamma 逐通道应用；颜色非法/LUT 无法解析时回退灰度并在 `invalid_luts` 记录。

### 合成与版面
- 每个通道归一化后乘 LUT RGB 相加，clip 到 [0,1]；RGB 输入直接使用。
- 面板网格 `ceil(sqrt(n))` 列；`imshow(interpolation='nearest')` 保持像素；面板编号左上，白字黑底。
- 比例尺：长度 = `scale_bar_um` 或按图宽 20% 选 1/2/5×10^n 的整数值；像素长度 = µm / pixel_size；白条 + 黑底 + `N µm` 文本。
- 无 `pixel_size_um` 时不画比例尺，只在报告中标记缺失。

### 报告
- `panel_report.json`：通道、共享范围、每面板尺寸/文件/标签、比例尺像素与物理长度、冲突、无效 LUT、未解决项、renderer/DPI。

## 修复规则

- 只统一显示设置和标注，不改原始像素。
- 非法 LUT 回退灰度，不保留错误颜色。
- 面板显示范围冲突以共享范围为准，记录被忽略的覆盖。
- 无像素尺寸时不伪造比例尺；无通道元数据时用默认色但报告。

## 失败处理

- 无图像：`status=empty`。
- 图像不可读/缺 numpy/PIL：`status=error`。
- 通道数少于元数据：缺通道不补，`status=partial`。
- 无像素尺寸：无比例尺，`status=partial`。
- LUT 非法：回退灰度，`status=partial`。

## 边界与限制

只支持 2D 荧光图；Z-stack 投影、时间序列、去卷积不在范围内；OME 只读取常用 Pixels/Channel 属性。

## 依赖

Python 3.10+；Pillow、numpy、matplotlib；TIFF 读取依赖 Pillow。PNG 渲染需要 PyMuPDF 等。

## 合成示例

自测运行时生成 3 通道 96×72 16-bit TIFF（DAPI/GFP/RFP），0.2 µm/px、5 µm 比例尺；断言比例尺 25 px、1 面板、3 通道、SVG 含 `(a)` 与 `5 µm`。另测 2 面板目录（标签 `(a)/(b)`、2 个比例尺）、非法 LUT（灰度+partial）、无像素尺寸（0 比例尺+partial）。`SELF-TEST PASS`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
