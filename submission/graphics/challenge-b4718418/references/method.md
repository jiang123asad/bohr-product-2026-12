# 方法说明：S03 荧光多通道面板与比例尺

## 目标

荧光 TIFF/OME 图需要拼多通道面板，统一亮度/对比度/LUT，添加面板编号和物理比例尺。

## 输入与归一化

多页 TIFF/PNG、面板目录或 `panels` 列表 + JSON/OME 元数据（通道名、颜色、显示范围、像素尺寸、比例尺）。

## 算法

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

## 不确定度

- 所有坐标/像素类结果都带像素量化或 bbox 估算误差；报告中逐项给出，不把估算写成精确值。
- 缺失数据、缺失标定、缺失字体、缺失像素尺寸都进入 `uncertainty`/`missing`，而不是被默认值掩盖。
- 统计类结果注明是“原始观测重算”还是“汇总表代数换算/近似”。

## 可复现性

- 不使用随机数；如绘图需要抖动（散点），固定随机种子并在报告中说明。
- 输出 SVG 中的文本保持可编辑；PNG 只从最终 SVG 渲染。
- `result.json` 记录 `skill_version`、源文件、产物 sha256 和验证摘要。
