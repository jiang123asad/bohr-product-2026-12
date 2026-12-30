# 提交说明：S03 荧光显微组图与比例尺

## 好任务

面向“多通道荧光显微组图与比例尺”任务：输入是 `figure.json`（`width_cm` 与 1–4 个有序样品）、多页 16 位灰度 TIFF，以及 OME-XML（tag 270）或同名 JSON 元数据（物理像素尺寸、位深、通道名与发射波长）。期望产出是可编辑文字的 `figure.svg`、`figure.pdf`、300 dpi `figure.png`、精确结构的 `figure_info.json` 与平台 `result.json`：一行一样品、一列一通道（按发射波长升序），通道数 ≥ 2 时末列 `Merge`；同通道跨样品共享线性显示范围；按波长波段伪彩合成；每个样品按自身物理像素尺寸绘制 `1/2/5 × 10^n` 比例尺并保持完整视野与原始纵横比。

明确不处理：Z-stack 投影、时间序列、去卷积、细胞计数、分割、病理诊断；不裁剪/翻转/旋转/非等比拉伸图像，不重绘显微结构。这个任务值得做，是因为组图里最容易出错且最影响可比性的正是通道顺序、显示范围不一致、比例尺换算与图稿/记录不一致，需要一套可验证、可复现的确定性流程。

## 好作品

- **双入口兼容**：`make_figure.py <输入目录> <输出目录>` 按平台契约直接产出全部文件；旧 `scripts/run.py` / `render_panels.py` 与 `selftest` 原样保留并继续通过，不破坏已有做法。
- **元数据稳健解析**（`scripts/panelmeta.py`）：仅用 Pillow 逐页读取 TIFF；OME-XML 支持命名空间、`&#181;` 字符引用、`TiffData` 页→通道映射；JSON 支持大小写不敏感键、嵌套容器、`nm/µm/μm/um` 单位换算、可选页序字段；跨样品按通道名对齐并按发射波长升序排布列。
- **显示范围与合成**：每通道合并全部样品原始像素，取 0.5/99.5 百分位并强制校验 `display_min ≤ 中位数`、`display_max ≥ 99 百分位`；`figure_info.json` 写入的范围即 `imshow` 实际使用的 `vmin/vmax`；单通道为灰度，`Merge` 按 `<490` 蓝、`490–560` 绿、`560–640` 品红、`≥640` 灰白相加，禁止红绿配色。
- **版式与比例尺**：统一网格计算列宽、行高、列间距与行间距，面板等比居中；所有文字 7 pt（6–8 pt 内）；比例尺选离 20% 最近且落在 8%–40% 的 `1/2/5×10^n` 长度，无描边矩形保证可见长度精确，标注单位 `µm` 或 `nm`（`<1 µm` 用整数 nm，禁用 `um`）；同一 matplotlib 图导出 SVG（`svg.fonttype='none'`）、PDF 与 300 dpi PNG，避免三者内容漂移。
- **独立校验**（`scripts/validate.py`）：重读源 TIFF/元数据，检查 `figure_info.json` 精确结构、范围约束重算、`gid` 齐全唯一、面板纵横比/对齐/间距一致、文字 6–8 pt、比例尺换算与 SVG 实测长度 `<1%` 误差及 8%–40% 占比、嵌入位图方向/灰度映射/Merge 颜色/分辨率、PNG 300 dpi 与 PDF 有效、`figure_report.json` 几何与报告一致。
- **契约与诊断**：`output_contract` 原样复制；`contract_compliance` 映射可识别键，不能识别的键保持 `null` 列入 `unmapped`；`contract_selfcheck` 逐键给出 `filled`/`unmapped_null`/`missing_null` 与 `all_resolved`。异常（`issues`）、不确定（`uncertainty`）、缺失（`missing`）三列独立，不混放。
- **合成示例与复现**：`examples/make_synthetic_case.py` 生成 `figure.json + ctrl.ome.tif + sirna.tif/sirna.json`（含打乱页序与 mixed-case 键）；`examples/reproduce.md`、README 与 SKILL 给出完整命令。

## 好效果

以下均为本地合成样例验证，不代表正式案例结果：

- `python -X utf8 -B scripts/selftest.py` 输出 `SELF-TEST PASS`。覆盖：
  - 旧入口：1 面板/3 通道/5 µm=25 px；2 面板目录；非法 LUT 回退灰度且 `issues` 单列；无像素尺寸不画比例尺且进入 `uncertainty`。
  - 契约入口：2 样品×3 通道（OME nm + JSON `um` 与 mixed-case、打乱页序）通过独立校验；1 通道×2 样品（8.3 cm）无 Merge/无 `chlabel-merge`；4 样品×4 通道覆盖蓝/绿/品红/灰白四波段（`nm/µm/&#181;m/um`、12/16 位、循环页序）；`output_contract` 映射与 `unmapped_extra` 自检；缺像素尺寸时无比例尺、`figure_info.pixel_size_um=null`、`status=partial`；缺通道占位与默认位深 16 时 `status=partial`；示例生成器产物通过完整校验。
  - 额外人工验证：同案例不同样品图像尺寸不同（8.3 cm、4 样品）通过；单样品文件缺失时异常/缺失单列且结构校验通过；OME `TiffData` 页序打乱映射正确；缺 `figure.json` 返回码 1 且写出 `result.json`；512×512×3 通道×2 样品本地耗时约 1.4 s。
- 负向验证：篡改 `figure_info` 显示范围、SVG 比例尺文字（`2 um` 或 `7 µm`）、删除 `merge-2` `gid`、改动 `output_contract`，`validate.py` 均返回退出码 1 并给出对应错误。

仍会失败或有限制的情况：只支持 2D 多页 16 位灰度 TIFF；OME 只解析常用 `Pixels`/`Channel`/`TiffData` 属性；若某样品的通道列表顺序与 TIFF 页顺序既无 `TiffData` 也无 `page_channels`/`page` 字段可对应，则按“列表顺序即页序”解释；缺发射波长的通道只能按元数据顺序排布并用灰白 Merge；未知像素尺寸单位按 `µm` 假设并在 `uncertainty` 明示。
