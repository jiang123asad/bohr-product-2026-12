# 方法说明：S03 荧光显微组图与比例尺

## 目标

把 1–4 个样品的多通道 16 位灰度荧光 TIFF 排成一行一样品、一列一通道（按发射波长升序）的组图；通道数 ≥ 2 时末列加 `Merge`。同一通道在所有样品间使用同一个线性显示范围；单通道面板为灰度；`Merge` 按发射波长波段伪彩相加；每个样品按自身物理像素尺寸绘制 `1/2/5 × 10^n` 比例尺；输出 `figure.svg`、`figure.pdf`、`figure.png`（300 dpi）、`figure_info.json` 与 `result.json`。

## 入口

- 平台契约入口：`python -X utf8 make_figure.py <输入目录> <输出目录>`（包根目录）。
- 旧通用面板入口：`scripts/run.py --input case.json --out <输出目录>`，以及 `scripts/render_panels.py <图像或目录> <metadata.json> <输出目录>`；保持兼容。

## 输入与元数据归一化

### 图像读取
- 只用 `PIL.Image` + `seek(i)` 读取多页 TIFF，兼容环境不安装 `tifffile` / `scikit-image` 的约束。
- 多页均为 16 位灰度；若遇到 3 维数组，退化为前三个通道均值并记异常。
- 记录每页原始尺寸与总页数；页面不裁剪、不缩放、不旋转。

### OME-XML（TIFF tag 270）
- 读取 `ImageDescription`（tag 270），解析 XML（兼容命名空间、`&micro;` 与 `&#181;` 字符引用）。
- 从 `Pixels` 读取 `PhysicalSizeX`、`PhysicalSizeXUnit`（缺省 `µm`）、`SignificantBits`（缺省 `16`）、`SizeC/SizeZ/SizeT`。
- 从各 `Channel` 读取 `Name`、`EmissionWavelength`（默认单位 nm）、`Color`。
- 若存在 `TiffData`，按 `FirstC`/`PlaneCount` 生成“IFD 页 → 通道索引”映射；否则页序与 `Channel` 顺序一致。

### 同名 JSON（普通 TIFF）
- 后缀剥离：反复去掉 `.ome` / `.tif` / `.tiff`（大小写不敏感）后取 `<base>.json`；另尝试普通 stem 的 `.json`。
- 键名大小写不敏感，并在 `Pixels` / `image` / `ome` / `metadata` 等嵌套对象内查找：`PhysicalSizeX`、`PhysicalSizeXUnit`、`SignificantBits`、`Channels`（每项 `Name`、`EmissionWavelength`）。
- 支持可选的页序信息：顶层 `page_channels` / `page_order`，或每通道的 `page` / `index`；若都没有，页序与 `Channels` 列表顺序一致。

### 单位换算与校验
- `nm → µm`：除以 1000；`µm` / `μm` / `um` / `micron`：×1；`mm`：×1000；`cm`：×10000。
- 像素尺寸合法范围文档值为 `0.065–0.5 µm`；越界记录 `pixel_size_out_of_range` 但保留原值，不静默截断。
- 未知单位：记录 `unknown_pixel_size_unit` 并按 `µm` 假设继续，同时写入 `uncertainty`。
- OME 与 JSON 同时给出像素尺寸且换算后不一致：记录 `pixel_size_conflict`，以 OME-XML 为准。
- 位深缺省 16，并检查像素最大值是否超过 `2^bit_depth - 1`（超过则记异常，不改像素）。

### 通道对齐与列顺序
- 每个样品得到 `channels = [{name, emission_nm, page_index}]`；同名通道（去空白、大小写不敏感）跨样品合并为同一规范通道。
- 规范通道按 `EmissionWavelength` 升序排列；同波长按首次出现顺序与名称稳定排序；缺波长排在其后并记异常/不确定。
- 不同样品的 TIFF 页序可以不同：先按通道名映射到各自页，再对齐到规范列顺序。
- 同一样品缺某通道：该格画黑色占位（不伪造像素），记 `channel_missing_in_sample` 与 `missing`。

## 共享显示范围

- 对每个规范通道，合并所有样品中该通道的原始灰度像素（不含缺失占位）。
- 统计 `p0.5、median、p99、p99.5、min、max`。
- 取 `display_min = floor(p0.5)`、`display_max = ceil(p99.5)`；再强制
  `display_min = min(display_min, floor(median))`、`display_max = max(display_max, ceil(p99))`；
  若退化（`display_max <= display_min`）则覆盖数据 min/max，仍相等时 `display_max = display_min + 1`。
- 这样可保证：
  - `display_min ≤ 合并像素中位数`；
  - `display_max ≥ 合并像素 99 百分位`；
  - `display_min < display_max`。
- 单通道面板用 `imshow(arr, cmap='gray', vmin=display_min, vmax=display_max, interpolation='nearest')`；`figure_info.json` 记录同一对原始灰度值，独立校验会从源图重算统计并比对。
- 旧 `run.py` 兼容元数据给定范围：元数据给定时优先，否则 0.5–99.5 百分位；每面板覆盖若不同则忽略并记冲突。

## Merge 伪彩

- 每个通道按共享范围线性归一化：`x = clip((arr - display_min) / (display_max - display_min), 0, 1)`。
- 按发射波长选波段色并相加：`merge_rgb = clip(Σ x_k × band_rgb_k, 0, 1)`（各通道使用同一显示范围）。
- 波段表：

| 发射波长 | 波段 | RGB |
|---|---|---|
| `< 490 nm` | 蓝 | `(0, 0, 1)` |
| `490–560 nm` | 绿 | `(0, 1, 0)` |
| `560–640 nm` | 品红 | `(1, 0, 1)` |
| `≥ 640 nm` | 灰白 | `(1, 1, 1)` |

- 边界约定：`<490` 蓝，`[490,560)` 绿，`[560,640)` 品红，`>=640` 灰白；禁止红绿配色。
- 缺波长：波段回退为灰白并记 `emission_wavelength_missing` / `merge_band_fallback_gray`。

## 比例尺

- 视野宽度 `FOV_um = 图像像素宽 × pixel_size_um`。
- 枚举 `length = m × 10^e`（`m ∈ {1,2,5}`），仅保留 `frac = length / FOV_um ∈ [0.08, 0.40]` 的候选，取 `|log(frac / 0.2)|` 最小者（并列取较大 frac）。
- `比例尺像素 = length_um / pixel_size_um`，`frac = 比例尺像素 / 图像像素宽 = length_um / FOV_um`。
- 标注：`length_um ≥ 1` 用 `N µm`（整数）；`length_um < 1` 用 `N nm`（整数，如 `200 nm`）；禁用 `um`。
- 绘制：在样品第一通道面板内画无描边白色矩形（`gid='scalebar-<i>'`），外加深色底衬；上方文字 `gid='scalelabel-<i>'`。矩形无描边，可见宽度等于几何宽度。
- 校验公式（`make_figure.py` 内部审计 + `validate.py` 独立复核）：
  - `|pixels × pixel_size_um - length_um| ≤ 1e-9`；
  - `|pixels / width_px - length_um / FOV_um| ≤ 1e-12`；
  - SVG 实测 `bar_bbox_width / panel_bbox_width` 与 `length_um / FOV_um` 相对误差 `< 1%`；
  - 实测占比在 `[8%, 40%]`，比例尺位于所属样品的某一幅图内；
  - 标注数值为 `1/2/5 × 10^n` 且 `标注值换算 µm == length_um`。
- 无 `pixel_size_um`：不画比例尺、不伪造，`figure_info.json` 写 `null`，记 `missing`。

## 版面与间距一致性

- 物理宽度：`width_mm = width_cm × 10`；图宽 `W_in = width_cm / 2.54`。
- 页边距：左侧按 7 pt 样品名最大宽度动态计算（带上限），右侧/上下固定；列间距 `clamp(0.015·W_in, 0.04, 0.12) in`，行间距 `clamp(0.028·W_in, 0.07, 0.18) in`。
- 列宽 `col_w = (W_in - left - right - (n_cols-1)·col_gap) / n_cols`；每个样品行高 `row_h_i = col_w × max(h/w)`（该样品各通道页的最大纵横比）。
- 每个面板在所属网格单元内等比居中：`scale = min(cell_w / w, cell_h / h)`，`panel_w = w·scale`，`panel_h = h·scale`。正常同尺寸通道恰好铺满单元，保纵横比且同列等宽、同行等高、间距一致。
- 文字统一 7 pt（落在 6–8 pt 内）：列标题 `chlabel-<k>` / `chlabel-merge`，行标签 `name-<i>`，比例尺标注 `scalelabel-<i>`。
- 栅格分辨率：matplotlib 图以 `dpi=300` 保存，SVG 嵌入位图宽度等于 300 dpi 面板像素宽，因此 ≥ `min(原图像素宽, 成品 300 dpi 面板宽)`；PNG 为同一图的 300 dpi 导出，保证 SVG/PDF/PNG 内容一致。

## 必填 `gid`

| 元素 | `gid` |
|---|---|
| 单通道灰度图（每幅一次 `imshow`） | `img-<i>-<k>` |
| 合成图（通道数 ≥ 2） | `merge-<i>` |
| 通道列标题 / 合成列标题 | `chlabel-<k>` / `chlabel-merge` |
| 样品行标签 | `name-<i>` |
| 比例尺图元 / 数值标注 | `scalebar-<i>` / `scalelabel-<i>` |

`i` 从 1 起按 `figure.json` 顺序；`k` 从 1 起按波长升序。

## 报告与不确定度

- `figure_report.json`：输入配置、版面 mm 值、面板矩形、通道顺序/波长/波段色/共享范围统计与校验、每样品元数据来源/页映射/位深/像素尺寸/比例尺换算校验、`gid` 清单、内部审计明细，以及三列 `anomalies` / `uncertainties` / `missing`。
- `result.json`：`issues` / `uncertainty` / `missing` 三个独立列表；异常代码与不确定假设逐条写明，不混放。
- 统计值标注来源（原始像素重算 vs 缺省值），不把估算写成精确观测；不编造缺失值。
- 可复现：无随机数；通道/样品顺序确定；同一输入产生相同几何、范围与标注。
