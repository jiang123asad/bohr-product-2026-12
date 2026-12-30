# 失败模式、修复边界与诚实降级

| 失败 | 检测方式 | 行为 |
|---|---|---|
| 要求 JSON 缺失/不可解析 | 文件打开与 `json.load` 异常 | 退出 1，打印错误；不生成图 |
| 脚本无 `make_figure()` 或返回非 Figure | 导入/调用/类型检查 | `status=error`，写 result 与空 checks 的 preflight，退出 1 |
| 原图尺寸或纵横比不满足高度上限 | 原 figsize 与 `max_height_mm` | 宽度严格按 `width_mm`，高度压到上限，按比例缩放字号/线宽并重排；无法避免的裁切如实记录 |
| 文字缺字形（CJK/稀有符号） | 当前字体 cmap 对比 | 换用覆盖整段文字的已安装字体并记录 `glyph_fallback`；无可用字体则保留缺字事实，不删文字、不虚报 |
| 字体未嵌入 PDF | `get_page_fonts(full=True)` 的 `ext` 为 `n/a`/空 | 用 `pdf.fonttype=42` 重导；仍失败则 `fonts.pass=false` |
| PDF 出现 Type 3 | 字体类型含 Type3 | embed 模式改用 TrueType；不能修则如实失败 |
| EPS 出现 Type 3 回退 | `/FontType 3 def` | 移除仅用于无 TrueType 光栅器的条件回退块，保留 `/FontType 42`；输出复核无 Type3 |
| 字体未按要求转曲 | outline 模式下 PDF 有字体/文字或 EPS 有 FontType/glyphshow | 重导为 `_draw_text_as_path` 路径；不栅格化整页 |
| 半透明残留 | PDF `/ca` `/CA` <1、`/SMask`、`/S /Transparency`、drawing opacity；TIFF alpha | 导出前按 `c_out=alpha*c+(1-alpha)*1` 拼合全部 RGBA 颜色/图像；不能修则 `transparency.pass=false` |
| 最小线宽不足 | PDF `get_drawings()` width；EPS `setlinewidth` | 导出前抬高全部描边，含刻度、端帽、标记、图例框、柱边、等高线、hatch；避免 `%.1f` 舍入向下；仍不足则如实失败 |
| TIFF 颜色/压缩不符 | Pillow mode 与 TIFF 标签 259 | 按 `RGB`/`CMYK`/`L` 转换，LZW 保存 `tiff_lzw`；不伪造标签 |
| DPI 标签或像素不符 | Pillow dpi/像素；PDF/EPS 图像像素与显示尺寸 | 按 `dpi` 真实渲染或重采样；禁止只改文件头 DPI 标签；不把插值放大说成恢复原生细节 |
| 文件超限 | 实际字节数 / 1048576 | PDF 无损重压缩；TIFF（未指定压缩时）LZW；EPS 去回退块/子集字体；仍超限则 `file_size_mb.pass=false` 并写 `uncertainty` |
| 目标文件无法读取 | 读取器异常/格式魔数不符 | `format.pass=false`，缺项写 fail，绝不写成通过 |
| Windows 临时目录含非 ASCII | `tempfile.gettempdir()` 非 ASCII | 自动切到 `C:\Temp`/`C:\Windows\Temp` 下的 ASCII 临时目录，导出后清理 |

## 通用原则

1. **先检测，再修复**：检测不到的差异不进入修复逻辑；修复后重新打开重新测量。
2. **只修导出层**：字体、颜色/透明度、线宽、压缩、排版缩放可改；原始数据、曲线几何、统计值不改，不补点、不造数。
3. **修不了就标记**：所有未解决项写入 `preflight.json` 的 `pass=false`、`result.json.uncertainty` 与 `validation.errors`，不能静默通过。
4. **不伪造**：不改 DPI 标签、不把位图放大说成原生高分辨率、不声称未运行的外部软件兼容。
5. **结构错误退出 1**：缺 `make_figure()`、要求不可读、导出异常时退出非零；已导出但检查失败时保留文件与报告、退出 0。
6. **格式边界**：EPS 不支持真正的半透明，`transparency_allowed=true` 时只有 PDF 保留 alpha；TIFF 以 8-bit 为主；字形回退依赖系统字体。
