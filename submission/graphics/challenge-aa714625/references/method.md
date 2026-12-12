# 方法说明：S06 出版级导出与预检

## 目标

需要把图导出为 SVG/PDF/TIFF/EPS/PNG，检查字体嵌入、DPI、色彩空间、SVG 合法性、PNG/SVG 一致性和元数据。

## 输入与归一化

含 `make_figure()` 的 Python 文件，或输入 SVG；可选标题/作者/关键词/DPI/宽度。

## 算法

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

## 不确定度

- 所有坐标/像素类结果都带像素量化或 bbox 估算误差；报告中逐项给出，不把估算写成精确值。
- 缺失数据、缺失标定、缺失字体、缺失像素尺寸都进入 `uncertainty`/`missing`，而不是被默认值掩盖。
- 统计类结果注明是“原始观测重算”还是“汇总表代数换算/近似”。

## 可复现性

- 不使用随机数；如绘图需要抖动（散点），固定随机种子并在报告中说明。
- 输出 SVG 中的文本保持可编辑；PNG 只从最终 SVG 渲染。
- `result.json` 记录 `skill_version`、源文件、产物 sha256 和验证摘要。
