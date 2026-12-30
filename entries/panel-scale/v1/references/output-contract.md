# 输出契约：S03 荧光显微组图与比例尺

## 契约入口产物

`python -X utf8 make_figure.py <输入目录> <输出目录>` 必须写出：

| 文件 | 内容 |
|---|---|
| `figure.svg` | 矢量组图；`svg.fonttype='none'`，文字为可编辑 `<text>`；显微图像为嵌入位图 |
| `figure.pdf` | 同一 matplotlib 图导出的矢量 PDF |
| `figure.png` | 同一图的 300 dpi 位图 |
| `figure_info.json` | 精确元数据（见下） |
| `figure_report.json` | 版式/范围/比例尺/`gid`/审计附件 |
| `result.json` | 平台统一结果契约 |

## `figure_info.json` 精确结构

```json
{
  "samples": [
    {
      "name": "Control",
      "pixel_size_um": 0.108,
      "bit_depth": 12,
      "channels": [
        {"name": "DAPI", "display_min": 210, "display_max": 3650}
      ]
    }
  ]
}
```

- 顶层键仅 `samples`；每个样品键仅 `name`、`pixel_size_um`、`bit_depth`、`channels`；每个通道键仅 `name`、`display_min`、`display_max`。
- `samples` 顺序与 `figure.json` 一致；`channels` 顺序与图上列顺序（发射波长升序）一致。
- `pixel_size_um` 为换算后的 µm 值（如 108 nm → 0.108）；物理像素尺寸或元数据缺失时为 `null` 并记入 `missing`。
- `bit_depth` 来自 `SignificantBits`，省略时为 `16`。
- `display_min` / `display_max` 为原始灰度整数，与图中 `imshow` 的 `vmin/vmax` 完全一致；同通道跨样品完全相同。

## `result.json` 最小字段

```json
{
  "case_id": "...",
  "challenge_id": "challenge-b4718418",
  "skill_version": "1.1.0",
  "status": "ok | partial | empty | error",
  "summary": "一句话结果",
  "output_contract": {},
  "artifacts": [
    {"path": "figure.svg", "kind": "svg", "sha256": "...", "bytes": 0}
  ],
  "sources": [
    {"path": "...", "sha256": "...", "bytes": 0, "kind": "image", "status": "ok"}
  ],
  "issues": [],
  "uncertainty": [],
  "missing": [],
  "figure_summary": {},
  "change_records": [],
  "validation": {"ok": true, "errors": [], "warnings": []},
  "contract_compliance": {"present": true, "filled": [], "unmapped": [], "keys_seen": []},
  "contract_selfcheck": {"present": true, "all_resolved": true, "keys": [], "unresolved": []}
}
```

- `artifacts` 只列真实产出且 sha256/字节数与文件一致。
- `sources` 记录 `figure.json`、`case.json`（若有）、各样品 TIFF 与同名 JSON 的 sha256/字节数/状态。
- `issues` / `uncertainty` / `missing` 是三个独立列表，不混放。

## `output_contract` 处理与字段自检

- 来源优先级：`case.json` 的 `output_contract` → `figure.json` 的 `output_contract` → `null`；有值时**原样复制**（键名、嵌套、顺序不改）。
- `contract_compliance` 把可识别键映射到 `result` 字段或对应产物路径（如 `figure_svg → figure.svg`、`figure_pdf → figure.pdf`、`figure_png → figure.png`、`figure_info → figure_info.json`、`figure_report → figure_report.json`）；不能识别的键保持 `null` 并列入 `unmapped`。
- `contract_selfcheck` 对契约声明的每个键给出 `status`：
  - `filled`：结果中存在且非空（或已映射到存在的产物）；
  - `unmapped_null`：显式列入 `unmapped` 且值为 `null`；
  - `missing_null` / `empty_string`：未填充且未解释，进入 `unresolved`，`all_resolved=false`。
- `validate.py` 独立复核：契约原样相等、每个契约键已填充或显式 unmapped、`contract_selfcheck.all_resolved=true`、映射到的产物文件存在。

## 状态语义

- `ok`：核心产物齐全，内部审计与独立校验通过，`issues`/`uncertainty`/`missing` 均为空。
- `partial`：产物存在，但存在异常/缺失/假设降级或审计失败；逐条列在对应列表。
- `empty`：没有可用输入；不生成假图。
- `error`：输入不可读或结构错误；尽量写出 `result.json` 说明原因，进程退出码 1。

## `figure_report.json` 关键字段

- `config`：`width_cm`、`n_samples`、`n_channels`、`has_merge`、`n_columns`、`n_rows`。
- `layout`：图宽/高、页边距、`column_width_mm`、`column_gap_mm`、`row_gap_mm`、`row_heights_mm`、`panel_rects_mm`（每个面板的 `gid`、像素尺寸、mm 位置与宽高、纵横比误差、灰度/Merge 映射 MAE）。
- `columns`：列号、通道名、`emission_nm`、`band`/`band_rgb`/`band_rule`、`display_min`/`display_max`、`range_source`、`range_check`、像素统计。
- `scale_bars`：样品、面板、`pixel_size_um`、图像像素宽、`fov_um`、`length_um/nm`、`label`、`pixels`、`fraction_of_width`、`nice_length`、`conversion_check`、SVG 实测占比/误差、逐项 `checks`。
- `gids`：要求的全部 `gid` 清单。
- `anomalies` / `uncertainties` / `missing`：结构化诊断，与 `result.json` 对应字段一致。
- `validation`：内部审计的逐项检查与指标（`ok`、`checks`、`errors`、`metrics`）。

## 校验不变量（`scripts/validate.py`）

1. 产物存在、sha256/字节数一致；`figure.png` 300 dpi 且物理宽度匹配；`figure.pdf` 有效。
2. `figure_info.json` 精确结构、顺序、像素尺寸、位深、范围共享、范围整数，以及 `display_min ≤ median`、`display_max ≥ p99`（从源像素重算）。
3. SVG `gid` 齐全且唯一；单通道无 `merge`；面板宽高比误差 `< 1%`；同列对齐、同行对齐、行列间距在容差内均匀；行序/列序正确。
4. 全部 SVG 文字 6–8 pt；`name-<i>` 与样品名一致；`chlabel-<k>` 含通道名；`chlabel-merge` 含 `Merge`。
5. 比例尺在所属样品面板内；实测可见宽度与 `标注值 / (像素宽 × pixel_size_um)` 相对误差 `< 1%`；占比 `8%–40%`；标注为 `1/2/5×10^n` 且单位为 `µm`/`nm`（禁止 `um`）；`figure_report.json` 的换算校验为真。
6. 嵌入位图：按 SVG transform 还原显示方向后，单通道为灰度且映射与 `figure_info.json` 一致；Merge 与按波长波段相加的结果一致；嵌入位图宽度 ≥ `min(原图像素宽, 300 dpi 面板像素宽)`。
7. `figure_report.json` 的版式/面板矩形/列顺序/波段色/范围/比例尺与 SVG 实测和 `figure_info.json` 一致；诊断代码出现在对应 `result` 字段中。
8. `result.json` 字段、状态语义、`output_contract` 原样与逐键自检全部通过。
