# 好任务

本题是“科研绘图·规范导出与文件检查”：输入一份 12 字段的技术要求 JSON 和提供 `make_figure()` 的 matplotlib 作图脚本，要求按 `file_name` 导出单页 TIFF/PDF/EPS，并基于真实文件生成 `preflight.json` 与 `result.json`。需要同时处理物理宽度（±0.5 mm）、高度上限、300–1200 DPI、TIFF 的 RGB/CMYK/Grayscale 与 LZW、PDF/EPS 的字体嵌入或全部转曲、禁止半透明时的白底拼合、最小描边线宽、文件大小上限，以及导出后重新打开实测。

明确的适用对象是已经有作图脚本、只差规范导出与交付前检查的科研图稿；不处理科学数据分析、不重新设计图的内容，也不处理缺少 `make_figure()` 的纯位图输入或需要外部软件（Ghostscript/Inkscape）的转换。这个任务值得做，是因为“预览正常、导出出错”在投稿中很常见：边缘裁切、符号缺字、Type 3 字体、隐藏半透明、过细线条、DPI 标签与真实像素不符，都会在交付或评审环节返工；把导出规则、实测复核和失败说明固化成一个可执行 Skill，才能让 AI 的每次导出都可复现、可验证、可追责。

# 好作品

入口是根目录 `export_artwork.py`，调用方式严格按评测契约：`python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`。它只依赖预装的 matplotlib、numpy、Pillow、PyMuPDF（pypdf 可选作二次打开证据），不调用外部程序。

主要分工：

- `SKILL.md`：写明何时使用、输入 12 字段、输出契约、导出/复核步骤、修复与失败规则、自测命令与边界。
- `export_artwork.py`：读要求并原样保存为 `output_contract`；加载 `make_figure()`；按目标宽度与高度上限缩放整图（字号/线宽/刻度/标记同步缩放）并排版；按字体 cmap 修复缺字；按白底公式拼合所有 RGBA 颜色与图像；把全部描边（含刻度、端帽、标记、图例框、柱边、等高线、hatch）抬到最小线宽；`embed` 用 TrueType/Type42（非 Type 3），`outline` 把 PDF/PS `draw_text` 切到 Matplotlib 自带 `_draw_text_as_path` 做纯矢量转曲；按格式导出 TIFF/PDF/EPS；再用 Pillow/PyMuPDF/pypdf/EPS 解析器重新打开实测并写 `preflight.json`、`result.json`。
- `references/export-checklist.md`：按命名/格式、尺寸、DPI/位图、颜色与压缩、字体、透明度、最小线宽、文件大小、`output_contract` 自检、重新打开复核十组列出逐项检查、判定阈值与修复边界。
- `references/method.md`、`references/output-contract.md`、`references/failure-modes.md`：方法、字段契约与失败处理。
- `examples/`：合成图稿与 5 份要求 JSON；`scripts/selftest_export.py`：端到端自测；旧版 `scripts/run.py`、`validate.py`、`selftest.py`、`figurekit.py` 保留用于 SVG/多格式路线，不影响新入口。

判断规则：所有 `measured` 必须来自重新打开的真实文件；`preflight.json` 顶层固定 `file`/`checks`/`all_pass`，每项含 `required`/`measured`/布尔 `pass`，必填键按格式与 `transparency_allowed`/`compression` 推导；`all_pass` 严格等于所有检查的与运算；`result.json.contract_selfcheck` 逐项核对 12 字段、`file_name`、必填检查键、`all_pass` 一致性与产物 sha256。超出能力时如实 `pass=false` 并写 `uncertainty`，不伪造。

复用到新案例：只需替换要求 JSON 与作图脚本；新格式/新检查项在 `build_preflight` 与 `references/export-checklist.md` 中同步增加，并用 `scripts/selftest_export.py` 的临时合成图回归。

# 好效果

以下均为本地合成样例的实际运行结果，不代表任何正式案例分数。

1. `python -X utf8 scripts/selftest_export.py` 输出 `SELF-TEST EXPORT PASS`：
   - 合成图稿（半透明曲线/散点/RGBA inset、0.18/0.25 pt 细线、误差棒、图例框、希腊字母与数学符号）按 89 mm/300 DPI 导出 TIFF、PDF embed、PDF outline、EPS embed、EPS outline 五种主格式，全部 `all_pass=true`；TIFF 为 1051×689、RGB、LZW 标签 5、300 DPI；PDF embed 为 Type0/TrueType（无 Type 3）且可提取 `Time (s)`、`signal A`、`signal B`；PDF outline 无字体、无提取文字、仅有矢量路径；EPS embed 只有 `/FontType 42` 且含 `glyphshow`，EPS outline 无字体无文本操作；图内 300 DPI 位图实测有效 DPI ≥ 299.5，所有描边最小线宽 ≥ 0.5 pt。
   - 透明度：半透明红矩形在白底 PDF 中渲染中心像素为 (255,127,127)，蓝线（alpha=0.55）为 (131,180,213)，绿散点（alpha=0.4）为 (170,217,170)，均与 `c_out = alpha*c + (1-alpha)*1.0` 一致；PDF 内无 alpha < 1 的 ExtGState 或 SMask；`transparency_allowed=true` 时 PDF 保留 `/CA .5`。
   - 高度上限与线宽：3×8 in 高图要求 90 mm 宽、120 mm 高上限、0.8 pt 线宽、outline，结果 90×120 mm、最小线宽 0.8 pt（实测 ≥ 0.8）、文字全部转曲。
   - TIFF 颜色：Grayscale 600 DPI 为 `L` 模式；CMYK 300 DPI 为 `CMYK` 模式且 LZW 标签 5。
   - 失败诚实性：无 `make_figure()` 的脚本返回退出码 1，`result.json.status=error`，`preflight.json` 为 `all_pass=false` 且空检查。
2. 额外本地核查（不属于正式评测）：含色条/四面板的 constrained layout 图、contourf+contour+hatch+clabel 图、中文标题图、1200 DPI/180 mm 大 TIFF、超小文件上限均能正常导出或如实给出 `partial`/失败；中文缺字会切换覆盖字体并在 PDF 中提取到中文；1200 DPI 大 TIFF 用时约 3.4 s。
3. `python -X utf8 scripts/selftest.py` 仍输出 `SELF-TEST PASS`，说明保留的旧版多格式脚本未被破坏。

仍存在的限制：EPS 不支持真正的半透明，`transparency_allowed=true` 时只有 PDF 保留 alpha；字形回退依赖系统已安装字体；EPS 字体为 Type 42（部分期刊若只收 Type 1 需外部转换）；单个案例限时 120 秒，极端复杂的 1200 DPI 大图可能接近上限；未运行官方评分，无法据此推断正式得分。
