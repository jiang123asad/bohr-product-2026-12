# 方法说明：G04 中英文混排与字体排版

## 目标

在只改目标标签的前提下，按给定替换文字与语言版本完成文字修正、科学符号保真、字体回退和双语排版，并输出可复核证据。

## 输入与归一化

- `corrections`/`translations`/`glossary` 等表项解析出旧文本、目标文本、zh/en 对照与定位信息；兼容 `old`/`new`、`before`/`after`、`new_text`/`new_zh`/`new_en`、数组或按 id 索引的对象。
- `language` 归一为 `zh`、`en`、`bilingual`；`bilingual` 主行中文、次行英文，次行字号比例 0.82。
- 目标定位优先级：元素 `id`（含父组内唯一 `<text>`）→ 空白归一后的精确旧文本 → 去标记的旧文本签名 → 给定 `bbox` 与文字 bbox 相交/中心落入。位图只使用 `bbox`。
- `glossary` 词条标记为可选：在图中匹配不到时忽略，不导致 `not_found`；显式修订表仍要求每条都有结果。

## 算法

### 1. 文字与语言

- 只替换给定文本，不做翻译或语义改写。`new` 与 `zh`/`en` 同时存在时，目标语言字段优先；双语同时有 zh/en 时用两行。
- 英文模式包含中文时，若去掉中文仍有非空内容，则移除中文并记 `language_cleanup`；若全是中文，则保留原文并记 `language_violation`。中文模式只有英文时记 `zh_missing`，不猜译。
- 行内 `^{...}`/`_{...}` 解析为 `super`/`sub` run；`plain_text` 只删标记，不改变任何 Unicode 字符。

### 2. 科学符号保真

- 定义 CJK 区间（CJK 统一表意、CJK 标点、假名、谚文、全角形式）；Greek、`−`、`°`、`µ`、`±`、数学/箭头符号不属于 CJK。
- `symbol_inventory` 对 `minus_sign`、`hyphen_minus`、`greek`、`degree`、`micro`、`plus_minus`、`math`、`arrow`、`superscript`、`subscript`、`other_symbol` 计数。
- 应用后对 `el.itertext()` 与目标文本做去空白、去标记的签名比对；`text_fidelity=true` 才认为负号、希腊字母、单位、上下标与中文都保留；同时保存 `symbols_before`/`symbols_after`。校验器再次独立检查精确签名与符号清单。

### 3. 字体发现与回退

- `discover_fonts` 扫描系统字体目录；fontTools 读取字体名与 `getBestCmap()`；同一字体族可包含常规/粗体/斜体记录，优先常规字重。
- `choose_font_stack_for` 以非空白字符集合为待覆盖集，按“请求字体（latin/cjk/通用）→ CJK 回退列表 → 符号回退列表 → 按覆盖数排序的已安装字体”逐族扣除已覆盖字符，生成去重 CSS 字体栈。
- 拉丁/希腊/符号与 CJK 分开覆盖：混合标签得到例如 `Arial, 'Microsoft YaHei', sans-serif`；纯中文标签不会把无 CJK 覆盖的 Arial 放进栈；纯希腊/符号标签不会触发 CJK 字体。
- `coverage_known=true` 仅当每个非空白字符都被至少一个已安装且 cmap 可读的字体覆盖；`missing_chars` 是确认无字形的码点，`unverified_chars` 是 cmap 不可用时的未验证字符；`requested_missing` 记录本机不存在的请求族，仍保留在栈首并追加可用回退。

### 4. 换行、缩放与对齐

- `wrap_markup_lines` 把标记文本原子化（CJK 单字、拉丁词、空格、硬换行），按 `text_metrics` 的共享字宽表计算宽度；行首不放置 `，。、；：！？）】》」』”’％‰°,.!?;:)]}%`，行尾不放置开启标点；超长单词按字符硬断。run 保留脚本属性，换行不会拆断 `^{}`/`_{}`。
- 可用区域：在非旋转情况下，取包含标签锚点的最小非背景 `<rect>` 作为容器（排除整幅背景与过小边框）；否则用画布。左右/上下留边距，按原 `text-anchor` 计算最大宽度。
- 放不下时整体等比缩小（0.94 起步，结合宽度/高度比例，限制在 0.70–0.96），受 `min_font_pt` 保护；双语次行始终为当次主行的 0.82。仍放不下则标记 `overflow_x`/`overflow_y`，不截断、不缩整图。
- `apply_text`：每行首个 run 才写 `x` 与 `dy`，同一行后续 run 不重置 `x`；每个 `tspan` 写显式 `font-size`，上下标写 `baseline-shift` 与 0.72 倍字号；父元素写字体栈与主字号。
- bbox 计算会遍历 `tspan`：处理 `x`/`y`/`dy`、逐 run 字号、`baseline-shift`、`text-anchor`，并推进当前 x；双语两行整体参与容器/画布/重叠判断。
- 靠近底边或顶边时只移动目标文本，移动量换算到局部坐标；重叠时优先尝试上/下/左/右移动目标注释，候选位置必须仍在容器/画布内且不与其他文本重叠；无可行位置则记 `overlap_unresolved`。

### 5. 非目标保护与渲染

- 修改前后对全部非文本元素（tag、id、全部属性、顺序）计算哈希；对除目标外的所有 `<text>` 计算文本与属性哈希。两者都必须一致。
- `figure.svg` 保存后由同一 SVG 渲染 `figure.png`（PyMuPDF → cairosvg → rsvg-convert → Inkscape），PNG 写入 DPI 元数据。
- 位图路径：按 bbox 采样边缘像素得到背景色、采样框内高对比像素得到文字色；用单一覆盖全文的已安装字体重绘（双语两行、0.82 比例、原 `text-anchor` 或 `align`），自动缩小到框内；验证 bbox 外像素未变；再包一层嵌入 PNG 的 `figure.svg` 供契约与预览使用。
- `validate.py` 会重新渲染最终 SVG，与 `figure.png` 做 128×128 降采样平均绝对差与非白像素比例比对，防止“导出的 PNG 不是最终 SVG 的渲染”。

## 不确定度

- 字体覆盖依赖本机已安装字体与 fontTools；跨机器结果可能不同，以 `font_report.json` 为准。
- bbox 宽度按近似字宽表估算，不是真实字体度量；`validate.py` 用同一估算模型检查 containment，实际渲染以 PNG 复核。
- 容器识别是启发式：最小的、包含锚点的非背景矩形；复杂嵌套图形仍以画布和最终 PNG 为准。
- cmap 只验证码点覆盖，不验证字形美观、连字、复杂文字整形。
- 位图重绘无法恢复像素级原字体与抗锯齿；只在给定框内修改并明确标注。
