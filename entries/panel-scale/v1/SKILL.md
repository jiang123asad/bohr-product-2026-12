---
name: fluorescence-panel-scalebar
description: "S03 荧光显微组图与比例尺：读取 16 位灰度 TIFF 的 OME-XML 或同名 JSON 元数据，按发射波长从短到长排布通道列，统一每通道线性显示范围，按波长波段伪彩合成 Merge，按实际像素尺寸绘制 1/2/5×10^n 比例尺，输出 figure.svg、figure.pdf、figure.png、figure_info.json 与 result.json。"
version: 1.1.0
license: MIT
tags:
  - scientific-figures
  - fluorescence-microscopy
  - scale-bar
triggers:
  - 荧光显微组图、比例尺、统一显示范围、Merge 伪彩、figure_info.json
  - 平台评测入口 make_figure.py
inputs:
  - figure.json
  - "*.ome.tif 或 *.tif + 同名 .json 元数据"
outputs:
  - figure.svg
  - figure.pdf
  - figure.png
  - figure_info.json
  - figure_report.json
  - result.json
---

# S03 荧光显微组图与比例尺

## 何时使用

把一个或多个样品的多通道 16 位灰度荧光 TIFF 排成“一行一样品、一列一通道（按发射波长升序）”的组图，末列按规则合成 `Merge`，统一同一通道在所有样品间的线性显示范围，并按各样品的物理像素尺寸绘制比例尺。适用于带 `figure.json` 的组图任务，也兼容旧的通用面板报告任务。

不处理：Z-stack 投影、时间序列、去卷积、细胞计数、分割、病理诊断；不重绘、不篡改显微结构；不裁剪视野、不非等比拉伸、不旋转/翻转图像；不生成生图模型内容。

## 输入

- `figure.json`：`width_cm`（`8.3` 或 `17.1`）、`samples` 数组（1–4 个样品，按数组顺序从上到下；每项含 `name`、`file`）。可带 `output_contract`/`case_id`；同目录若存在 `case.json` 则读取其 `output_contract` 并原样保留到 `result.json`。
- 图像：多页 16 位灰度 TIFF。元数据二选一：
  - **OME-TIFF**：TIFF `ImageDescription`（tag 270）中的 OME-XML，`Pixels` 含 `PhysicalSizeX`、`PhysicalSizeXUnit`（省略默认 `µm`，允许 `&#181;` 字符引用）、`SignificantBits`（省略默认 `16`），每个 `Channel` 含 `Name`、`EmissionWavelength`（nm）；若存在 `TiffData`，按其 `FirstC` 将 IFD 页映射到通道。
  - **普通 TIFF + 同名 `.json`**：去掉 `.ome`/`.tif`/`.tiff` 后缀后取同名 JSON；键名大小写不敏感（如 `physicalSizeX`/`PHYSICALSIZEX`、`SignificantBits`、`Channels`），支持 `physicalSizeXUnit` 为 `nm`/`µm`/`μm`/`um`（以及 `&#181;` 文本实体）。若提供 `page_channels`/`page_order` 或每通道 `page`/`index`，按其把页映射到通道名；否则页序与 `Channels` 列表顺序一致。
- 不同样品的 TIFF 页顺序可以不同：先按通道名对齐，再按 `EmissionWavelength` 升序排成列。

## 调用方式

平台入口（评测器直接调用，脚本随包提交，不依赖运行时现写脚本）：

```bash
python -X utf8 make_figure.py <输入目录> <输出目录>
```

安装为 Skill 后（包根目录映射到 `/skills/weekly-skill/`）：

```bash
python -X utf8 /skills/weekly-skill/make_figure.py /input /app/output
python -X utf8 /skills/weekly-skill/scripts/validate.py --input /input --out /app/output
```

旧的通用面板报告入口仍保留并可用：

```bash
python -X utf8 /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output
python -X utf8 /skills/weekly-skill/scripts/render_panels.py <图像或目录> <metadata.json> <输出目录>
```

## 输出

`make_figure.py` 在输出目录写出：

| 文件 | 内容 |
|---|---|
| `figure.svg` | 矢量组图，`svg.fonttype='none'`，文字为可编辑 `<text>`，显微图像为嵌入位图 |
| `figure.pdf` | 同一 matplotlib 图导出的矢量 PDF |
| `figure.png` | 同一图的 300 dpi 位图 |
| `figure_info.json` | **精确结构**：`{"samples":[{"name","pixel_size_um","bit_depth","channels":[{"name","display_min","display_max"}]}]}`；`samples` 与 `figure.json` 同序，`channels` 与图上列顺序一致，显示范围为原始灰度值且与图中实际映射一致 |
| `figure_report.json` | 版式（列宽/行高/间距/面板矩形）、通道顺序与波段色、共享范围统计与校验、比例尺换算校验、异常/不确定/缺失三列、内部审计明细 |
| `result.json` | 平台统一结果契约：`case_id`、`challenge_id`、`skill_version`、`status`、`output_contract`（原样）、`artifacts`（sha256）、`sources`、`issues`、`uncertainty`、`missing`、`change_records`、`validation`、`contract_compliance`、`contract_selfcheck` |

## 工作流

1. 读取 `/input/figure.json`（及 `/input/case.json`、`/input/task.md` 若存在），确认 `width_cm`、样品顺序、文件路径和 `output_contract`。
2. 运行 `python -X utf8 make_figure.py /input /app/output`（或本地路径）；脚本自动完成元数据解析、通道排序、共享显示范围、Merge 合成、版面计算、比例尺和三种格式导出。
3. 查看 `result.json` 的 `status`、`issues`、`uncertainty`、`missing`：
   - `status=ok` 表示核心产物齐全、审计通过且无异常/缺失/不确定；
   - `status=partial` 表示产物已生成但存在异常、缺失或降级（逐条列在三个独立字段中）；
   - `status=error` 表示输入不可用，不伪造图像。
4. 运行 `python -X utf8 scripts/validate.py --input /input --out /app/output` 复核：退出 0 为结构通过，退出 1 为结构错误；逐条修复 `validation.json` 中的错误后重跑。
5. 本地合成自测：`python -X utf8 -B scripts/selftest.py`，应输出 `SELF-TEST PASS`。

## 规则清单（评测契约）

### 版面与文字
- 一行一样品（`samples` 顺序从上到下），一列一通道（按 `EmissionWavelength` 升序，从左到右）；通道数 ≥ 2 时末列加 `Merge`，单通道不画 `Merge`。
- 图像完整显示，保留原始纵横比（SVG 中面板宽高比与源图像误差 < 1%），不裁剪/翻转/旋转；面板在各自网格单元内居中，同列等宽、同行等高、行列间距一致。
- 所有文字 6–8 pt（本实现统一 7 pt）：通道列标题、`Merge` 标题、样品行标签、比例尺数值标注。

### 共享显示范围
- 同一通道在所有样品间使用完全相同的线性 `[display_min, display_max]`。
- 取该通道全部样品合并像素的 0.5/99.5 百分位（向下取整/向上取整），并强制校验：
  `display_min ≤ 合并像素中位数` 且 `display_max ≥ 合并像素 99 百分位`，`display_min < display_max`。
- `figure_info.json` 写入的整数范围即 `imshow(cmap='gray', vmin=display_min, vmax=display_max)` 使用的范围；单通道面板必须为灰度。

### Merge 伪彩
- 通道归一化后线性相加（使用同一显示范围），clip 到 `[0,1]`。
- 按发射波长选色：`< 490 nm` 蓝 `(0,0,1)`；`490–560 nm` 绿 `(0,1,0)`；`560–640 nm` 品红 `(1,0,1)`；`≥ 640 nm` 灰白 `(1,1,1)`；禁止红绿配色。

### 比例尺
- 每个样品根据自己的物理像素尺寸绘制；长度取 `1 / 2 / 5 × 10^n` 整数值。
- 选择离图宽 20% 最近且落在图宽 `8%–40%` 的候选长度；`比例尺像素 = length_um / pixel_size_um`，`占宽 = 比例尺像素 / 图像像素宽`。
- 可见长度（含描边/线端）用无描边矩形精确绘制，SVG 实测长度误差 < 1%（内部审计与独立校验均复核）。
- 标注单位使用 `µm` 或 `nm`（`< 1 µm` 用整数 nm，例如 `500 nm`），禁止 `um`。

### 必填 `gid`（`i` 从 1 起按 `figure.json`，`k` 从 1 起按波长升序）

| 元素 | 必填 `gid` |
|---|---|
| 单通道灰度图（每幅仅一次 `imshow`） | `img-<i>-<k>` |
| 合成图（仅通道数 ≥ 2） | `merge-<i>` |
| 通道列标题 / 合成列标题 | `chlabel-<k>` / `chlabel-merge` |
| 样品行标签 | `name-<i>` |
| 比例尺图元 / 数值标注（位于该样品第一通道面板内） | `scalebar-<i>` / `scalelabel-<i>` |

## 校验与自检

`scripts/validate.py` 在契约模式下独立重读源 TIFF/元数据并检查：

- 产物存在、sha256/字节数、`result.json` 字段与状态语义、`output_contract` 原样保留及逐键自检（每个契约键必须已填充、映射到存在的产物，或显式列入 `contract_compliance.unmapped` 且值为 `null`；`contract_selfcheck.all_resolved` 必须为真）。
- `figure_info.json` 精确结构、样品/通道顺序、`pixel_size_um`（nm→µm 换算）、`bit_depth`（默认 16）、同通道范围跨样品一致、范围对重算中位数/99 百分位的约束、范围整数。
- SVG：`gid` 齐全且唯一、单通道无 `merge`、面板宽高比 < 1% 误差、同行/同列对齐、行列间距均匀一致、样品从上到下与通道从左到右顺序、全部文字 6–8 pt、比例尺图元在所属样品面板内且实测长度与 `标注值 / (像素宽 × pixel_size_um)` 误差 < 1%、标注为 `µm`/`nm` 且非 `um`、长度为 `1/2/5×10^n`。
- 嵌入位图：显示方向（读取 SVG transform 的翻转后与源图比对）、灰度映射与 `figure_info.json` 范围一致、Merge 颜色与通道相加一致、嵌入位图宽度 ≥ `min(原图像素宽, 成品 300 dpi 面板像素宽)`。
- `figure_report.json` 的列顺序/波段色/范围/版式/比例尺换算记录与 SVG 实测和 `figure_info.json` 一致。
- `figure.png` 为 300 dpi 且宽度与物理宽度一致、非空白；`figure.pdf` 为有效 PDF。
- `issues`、`uncertainty`、`missing` 为三个独立列表；报告中的异常/不确定代码必须出现在对应结果字段中。

## 异常、不确定与缺失（单列）

`result.json` 与 `figure_report.json` 分别维护三个独立字段：

- `issues`（异常/冲突）：`image_file_missing`、`image_unreadable`、`pixel_size_conflict`、`pixel_size_out_of_range`、`unknown_pixel_size_unit`、`channel_metadata_missing`、`channel_missing_in_sample`、`extra_pages_ignored`、`emission_wavelength_conflict`、`channel_size_mismatch`、`pixel_values_exceed_bit_depth`、`internal_audit_failed` 等。
- `uncertainty`（假设/降级）：`pixel_size_unit_assumed_um`、`emission_wavelength_missing`、`merge_band_fallback_gray`、`width_cm_default`、`ome_xml_unparsed` 等。
- `missing`（缺失数据）：缺失的像素尺寸、通道元数据、通道页等，例如 `sample[Ghost].image_file`、`pixel_size`、`channel_metadata`。

三者不混放；任何异常/缺失/不确定都会使 `status=partial`，并在对应字段逐条说明。不会用默认值静默掩盖。

## 失败处理

- 缺 `figure.json` / 无样品 / 无任何可读图像：`status=error`，`result.json` 写明原因，退出码 1，不生成假图。
- 单个样品文件缺失或不可读：仍生成其余样品与占位行，异常与缺失单列，`status=partial`。
- 缺像素尺寸：不绘制比例尺，`figure_info.json` 对应 `pixel_size_um=null`，记入 `missing`，`status=partial`。
- 缺通道：该样品对应列画黑色占位，不伪造像素，记 `channel_missing_in_sample`。
- 缺发射波长：列顺序回退到元数据顺序，Merge 用灰白并记入 `uncertainty`。
- 像素尺寸单位未知：记录异常并按 `µm` 假设继续，同时写入 `uncertainty`。
- 元数据键大小写/嵌套差异：大小写不敏感解析，兼容 `Pixels`/`image`/`ome` 等嵌套容器。

## 边界与限制

- 只支持 2D 多页 16 位灰度 TIFF（`PIL.Image` + `seek(i)`），不依赖 `tifffile` 与 `scikit-image`；RGB/3D 输入会退化为灰度均值并记异常。
- 只读取常用 OME `Pixels`/`Channel`/`TiffData` 属性；不解析复杂 OME 全模型。
- 不分析生物学含义，不做细胞计数/分割/共定位/去卷积。
- `figure_report.json` 是审计与复现附件，不替代 `figure_info.json` 的精确结构。

## 依赖

- 契约入口 `make_figure.py`：Python 3.10+、`numpy`、`matplotlib`、`Pillow`。SVG/PDF/PNG 均由同一 matplotlib 图直接导出（SVG 设 `svg.fonttype='none'`），不需要 `tifffile`、`scikit-image` 或 PyMuPDF。
- 旧入口 `scripts/run.py` 的 PNG 预览若需 SVG→PNG，按 PyMuPDF → cairosvg → rsvg-convert → inkscape 顺序尝试；契约入口不依赖此链路。
- `scripts/validate.py` 仅把 PyMuPDF 作为可选 PDF 页数增强检查，缺失时跳过。

## 合成示例与复现命令

```bash
# 生成契约示例（figure.json + ctrl.ome.tif + sirna.tif/sirna.json，全部为合成数据）
python -X utf8 examples/make_synthetic_case.py <临时目录>/s03_case
python -X utf8 make_figure.py <临时目录>/s03_case <临时目录>/s03_out
python -X utf8 scripts/validate.py --input <临时目录>/s03_case --out <临时目录>/s03_out
cat <临时目录>/s03_out/figure_info.json
```

```bash
# 旧通用示例（case.json + metadata.json + 运行时生成的 stack.tif）
python -X utf8 examples/make_demo_tiff.py
python -X utf8 scripts/run.py --input examples/case.json --out <临时目录>/legacy_out
python -X utf8 scripts/validate.py --input examples/case.json \
  --result <临时目录>/legacy_out/result.json --report <临时目录>/legacy_out/validation.json
```

示例文件只含文本元数据；TIFF 在运行时生成，不进入包。示例均明确标注 `SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER`，只用于自测，不代表正式案例结果。

## 自测

```bash
python -X utf8 -B scripts/selftest.py
python -X utf8 -B examples/make_synthetic_case.py <临时目录>/s03_case
python -X utf8 -B make_figure.py <临时目录>/s03_case <临时目录>/s03_out
python -X utf8 -B scripts/validate.py --input <临时目录>/s03_case --out <临时目录>/s03_out
```

`selftest.py` 覆盖：旧 `run.py` 1 面板/3 通道/5 µm=25 px 与 2 面板目录、非法 LUT 灰度降级、无像素尺寸不画比例尺；以及 `make_figure.py` 的 2 样品×3 通道（OME nm + JSON mixed-case、打乱页序）、1 通道无 Merge、4 样品×4 通道覆盖四个波段、`output_contract` 逐键自检、缺像素尺寸、缺通道与默认位深；全部通过后输出 `SELF-TEST PASS`。
