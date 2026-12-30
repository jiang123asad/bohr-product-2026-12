# 失败模式：G04 中英文混排与字体排版

| 失败 | 检测方式 | 行为 |
|---|---|---|
| 拼写/单位错误 | 给定 `old` → `new` 精确替换；应用后 `text_fidelity` | 替换并记录 before/after；不一致标 partial |
| 负号被改成连字符 | `symbols_before`/`after` 中 `minus_sign`/`hyphen_minus` 与精确签名 | 不改写；校验器报 `text-exact`/`symbols-exact` |
| 希腊字母/°C/μm 丢失 | 符号清单 + 去空白签名比对 | 保留原字符；缺字记录 `missing_chars`，不替换成拉丁拼写 |
| 上下标错位/重叠 | 检查 `tspan` 的 `baseline-shift`、`x` 是否只在行首重置；bbox 逐 run 计算 | 生成正确内联 run；校验器检查标记未泄漏与 bbox |
| 中英文混排缺字体 | fontTools cmap 对每个非空白字符查覆盖；`coverage_known` | 追加覆盖字体形成 CSS 栈；缺字标 `missing_chars`，未知覆盖标 `unverified_chars` |
| 希腊/符号被误判为中文 | `is_cjk_char` 只认 CJK 区间 | 不触发 CJK 字体；拉丁/希腊/符号走请求字体 |
| 请求字体不存在 | 字体发现结果与 `requested_missing` | 保留请求名并追加真实可用回退；不伪造字体族 |
| 双语长标签溢出 | 容器/画布宽度与行宽比较；`overflow_x`/`overflow_y`；PNG 复核 | 换行 + 等比缩小到 `min_font_pt`；仍溢出则显式标记，不截断 |
| 文字缩到不可读 | `font_size_pt`、`fit_shrinks`、`min_font_pt` | 不突破最小字号；以 overflow 报告，不静默压字 |
| 文字重叠 | 目标文本与其他文本的 bbox 交集比 | 优先移动目标注释到无重叠位置；无可行位置记 `overlap_unresolved` |
| 文本压到容器外 | `bbox` 与 `container`/画布比较；校验器独立重算 | 移动/缩放目标文本；仍超界则校验失败 |
| 英文模式泄漏中文 | 语言归一、`language_cleanup`/`language_violation` | 有英文则移除中文并标 partial；纯中文则保留并标 `language_violation` |
| 双语只给一种语言 | `bilingual_incomplete` | 保留已有语言并标 partial，不猜译缺失行 |
| non-text 被改动 | 全部非文本元素属性哈希；校验器 `nontext-attributes`/几何 | `validate.py` 退出 1 |
| 非目标文字被移动/改样式 | 目标外 `<text>` 的文本与属性哈希 | `validate.py` 退出 1 |
| 改错目标/重复目标 | `id`、精确文本、bbox 匹配；目标元素去重 | `not_found`/`skipped`，标 partial；不静默覆盖 |
| 位图缺 bbox | 位图修订必须带 bbox/box/rect/region | 跳过并说明；不猜坐标 |
| 位图重绘越框 | bbox 外像素差 + 蒙版 | 校验失败；需修正 bbox 或字体缩放 |
| PNG 不是最终 SVG 的渲染 | 重新渲染最终 SVG，与 PNG 降采样比对 | 校验报 `png-from-svg` |
| 契约字段缺失 | `contract_compliance` 字段映射、`unmapped`、`required_files` | 尽可能映射；缺失字段/文件标错，校验退出 1 |

## 通用原则

1. **先检测，再修复**：检测不到的差异不进入修复逻辑。
2. **只修允许修的层**：目标文字/字体/字号/行距/位置可改；非目标文本、数据几何、颜色、指示关系与受保护版本不得改。
3. **修不了就标记**：`missing_chars`、`unverified_chars`、`overflow_x`/`overflow_y`、`overlap_unresolved`、`not_found`、`language_cleanup` 必须进入产物与 `uncertainty`，不能静默通过。
4. **不伪造**：不补数据点、不造比例尺、不编造翻译、不把未知覆盖说成已验证。
5. **结构/保真错误退出 1**：`validate.py` 对缺失产物、哈希不符、契约字段缺失、文本/符号不符、非目标被改、溢出或重叠、PNG 与 SVG 不符返回非零。

## 本任务的已知边界

- fontTools cmap 只能判断码点覆盖，不能判断字形美观、连字或复杂文字整形；阿拉伯文、印度文整词整形不在范围内。
- 位图路径无法恢复原字体与抗锯齿，只在给定 bbox 内重绘。
- 字体和渲染器依赖本机环境，跨机器结果可能不同；以 `font_report.json` 与 `validate.py` 的实际输出为准。
