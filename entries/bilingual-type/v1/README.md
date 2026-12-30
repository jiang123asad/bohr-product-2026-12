# G04 中英文混排与字体排版

科研图内标签的拼写错误、科学符号缺失、中英文混排缺字，以及双语标注的换行、字号、避让问题。流程为：读契约与替换表 → 修文字与语言版本 → 选可覆盖字形的字体栈 → 换行/缩放/定位 → 写产物并独立复核。

## 目录

```text
.
├── SKILL.md                 # Skill 入口与执行步骤
├── SUBMISSION.md            # 好任务 / 好作品 / 好效果
├── README.md
├── references/
│   ├── method.md            # 方法、符号与版式规则
│   ├── output-contract.md   # 输出契约与字段映射
│   └── failure-modes.md     # 失败模式与处理
├── scripts/
│   ├── figurekit.py         # SVG/字体/渲染/契约共享工具
│   ├── run.py               # 主处理（SVG 与位图回退）
│   ├── validate.py          # 独立校验（错误退出 1）
│   └── selftest.py          # 合成端到端自测
└── examples/
    ├── case.json            # 基础双语合成案例
    ├── labels.xml           # SVG 根元素，.xml 文本扩展名
    ├── symbols_case.json    # 负号/希腊字母/上下标/窄框合成案例
    ├── symbols.xml          # SVG 根元素，.xml 文本扩展名
    └── repro.sh             # 复现命令
```

## 快速开始

```bash
python3 -X utf8 scripts/run.py --input examples/case.json --out /tmp/g04-out
python3 -X utf8 scripts/validate.py --input examples/case.json --result /tmp/g04-out/result.json --report /tmp/g04-out/validation.json
python3 -X utf8 scripts/selftest.py
```

`examples/repro.sh` 提供同样的相对路径命令。`run.py` 默认输入 `/input/case.json`、输出 `/app/output`，也可用位置参数 `run.py CASE_JSON OUT_DIR`。

## 输入约定

- **图稿**：`figure`/`svg`/`image`/`file` 指向 SVG（`.svg`，或根元素为 `<svg>` 的 `.xml`）时直接编辑 `<text>`；指向 PNG/JPG 时按每条修订的 `bbox`/`box`/`rect`/`region` 重绘该框（位图路径会统一选一个能覆盖全文的已安装字体）。
- **修订表**：`corrections`、`labels`、`text_fixes`、`replacements`、`text_corrections`、`edits`、`translations` 可为数组或按 id 索引的对象。每条兼容：
  - 旧文本：`old`、`old_text`、`before`、`current`、`original`、`from`、`source_text`；
  - 新文本：`new`、`new_text`、`corrected`、`replacement`、`target_text`、`after`、`text`（仅在没有旧文本或与旧文本不同）；
  - 语言：`zh`/`cn`/`chinese`/`new_zh`、`en`/`english`/`new_en`；
  - 定位：`id`/`target_id`/`element_id`/`label_id`/`text_id`，或精确旧文本，或 `bbox`（位图必须提供）。
- **术语表**：`glossary`/`terms`/`dictionary` 可作为可选替换源；`glossary` 中的词条若在图中找不到对应标签会被忽略，不因此判失败。
- **语言**：`language`/`lang`/`target_language`/`output_language` 取 `zh`、`en`、`bilingual`（兼容 `cn`、`zh-en`、`中英` 等别名）。`bilingual` 主行中文、次行英文，次行字号为主行 0.82。
- **字体**：`font.font_family`、`latin_font`、`cjk_font`、`min_font_pt`；也接受顶层同名键或字符串 `font`。
- **行内标记**：`^{...}` 与 `_{...}` 转为 SVG `tspan` 的 `baseline-shift`。换行不会拆断标记，也不会把上下标 run 的 `x` 重置到行首。
- **位图 bbox**：支持 `[x0,y0,x1,y1]`、`{x,y,w,h}`、`{x,y,width,height}`、`{x0,y0,x1,y1}`、`{left,top,right,bottom}`，以及 0–1 归一化坐标；若四元组后两项小于前两项则按 `[x,y,w,h]` 解释。

## 文字与字体规则

1. 只使用给定文字，不翻译、不改写科学限定语。英文模式若只给中文，会移除中文并记 `language_cleanup`，结果标 `partial`；若无任何可用英文则保留原文并记 `language_violation`。
2. `is_cjk_char` 只把 CJK 文字、CJK 标点、假名、谚文与全角形式当 CJK；希腊字母、`−`、`°`、`µ`、`±`、箭头与数学符号按拉丁/符号处理，不会误触发中文字体。
3. 字体栈由真实 cmap 覆盖决定。混合标签会得到如 `Arial, 'Microsoft YaHei', sans-serif` 的栈：拉丁与希腊字符走请求字体，中文走中文回退字体。没有字体覆盖的码点写入 `missing_chars`，不替换成拼音、英文或问号。
4. `coverage_known=false` 表示 fontTools 或字体 cmap 不可用；`unverified_chars` 列出未验证字符。两者均进入 `uncertainty`，不声称已验证。
5. 原始字体请求名若本机不存在，会保留在栈首并记录 `requested_missing`，同时追加真正可用的回退字体。

## 版式与保真规则

- 可用宽度取目标文字所在最小矩形容器（排除整幅背景）或画布，并留边距；可用高度同理。
- 英文在空格处断行，中文在字符间断行；避免行首闭合标点、行尾开启标点；过长单词按字符硬断。`wrap_markup_lines` 以原子为单位换行，保证 `^{}`/`_{}` 完整。
- 放不下时按比例整体缩小，受 `min_font_pt` 保护；双语次行按 0.82 同步缩小。仍放不下则 `overflow_x`/`overflow_y=true`，不截断、不缩放整幅图。
- 双语两行都继承原 `text-anchor`，整体参与 bbox、容器和重叠计算。靠近底边时只移动目标文本；重叠时优先尝试上下左右移动目标注释，并检查移动后仍在容器/画布内。
- 每条应用后的文本会做“去空白与标记”的精确签名比对，`text_fidelity` 证明负数符号、希腊字母、单位、上下标和中文没有被丢失或替换；`symbols_before`/`symbols_after` 保存符号类别计数。
- 修改前后对全部非文本元素做属性哈希，对全部非目标文本做文本+属性哈希；`preservation` 记录结果，`validate.py` 还会独立重算。

## 输出

| 文件 | 内容 |
|---|---|
| `figure.svg` | 修正后的可编辑 SVG（位图输入时为嵌入修正位图的包装 SVG） |
| `figure.png` | 由最终 `figure.svg` 用 PyMuPDF/cairosvg/rsvg/Inkscape 链渲染；带 DPI 元数据 |
| `labels.json` | 逐条 before/after、行文本、行字号、角色、字体栈、覆盖率、bbox、容器、符号清单、保真标志 |
| `font_report.json` | 请求字体、实际字体族、字体栈、已验证/未知覆盖、缺失码点、请求缺失字体 |
| `result.json` | `case_id`、`challenge_id`、`skill_version`、`status`、`summary`、原样 `output_contract`、`artifacts`（含 sha256/bytes）、`sources`、`label_audit`、`issues_summary`、`preservation`、`render`、`change_records`、`uncertainty`、`missing`、`validation`、`contract_compliance` 与契约字段 |

`contract_compliance` 会把契约字段映射到真实产物或结果字段（如 `figure_svg`→`figure.svg`、`figure_png`→`figure.png`、`labels`→`labels.json`、`font_report`→`font_report.json`），并检查 `required_files`；无法映射的键保留 `null` 并列入 `unmapped`。

## 校验

```bash
python3 -X utf8 scripts/validate.py --input CASE_JSON --result OUT/result.json --report OUT/validation.json
```

校验项包括：结果存在、`case_id` 与 `status`、`output_contract` 原样复制、契约字段非空、必需文件与产物 sha256/字节数、核心产物齐全、逐条状态与字体族、`text_fidelity`、overflow、双语字号比、目标元素精确文本与符号清单、bbox 在画布/容器内、目标文本重叠、`font_report`、非文本属性/几何未变、非目标文本未变、PNG 可读/非空/宽高比/DPI，以及把最终 SVG 重新渲染后与 `figure.png` 做降采样像素比对。默认启用重渲染比对，可用 `--no-render-check` 跳过。错误退出 1。

## 自测与合成示例

```bash
python3 -X utf8 scripts/selftest.py
```

自测覆盖：

- 基础双语 `examples/case.json`：3/3 文本应用、英文模式不泄漏中文、契约字段映射、严格校验；
- `examples/symbols_case.json`：U+2212 负号、希腊字母、°C/μm、`CO_{2}` 下标与 `10^{−3}` 上标、窄矩形容器内双语换行与缩放、底边标注上移、无标记泄漏；
- 位图回退（Pillow 与已安装字体可用时）：按 bbox 重绘双语两行并验证 bbox 外像素不变；
- 篡改检查：改动折线后 `validate.py` 必须返回非零。

以上均为合成样例，不是正式案例或官方评测结果。`examples/repro.sh` 可直接复现。

## 依赖与限制

- Python 3.10+；标准库即可运行核心逻辑。
- 可选：fontTools（真实 cmap 覆盖；缺失时 `coverage_known=false` 并标 partial）、Pillow（PNG 信息、位图路径）、PyMuPDF 或 cairosvg/rsvg-convert/Inkscape（SVG 渲染）。无渲染器时 `figure.png` 缺失，结果标 `partial`，校验报错。
- 字体发现扫描本机字体目录，跨机器结果可能不同。
- fontTools cmap 只能证明码点存在，不能证明字形美观、连字或复杂文字整形；阿拉伯文、印度文整词整形不在范围内。
- 位图路径无法恢复原图像素级字体与抗锯齿；仅在给定 bbox 内重绘，并在 `uncertainty` 说明。
- 本包不包含 PNG/PDF/TIFF 等二进制素材；示例与自测产物都在运行时的临时目录生成。
