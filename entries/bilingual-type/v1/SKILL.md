---
name: bilingual-text-typesetting
description: "科研绘图文字修正与中英双语排版：按给定替换表或对照表核对符号，选择中西文字体回退，安排换行字号与位置，防溢出重叠，并从最终图稿复核渲染。"
version: 1.1.0
license: MIT
tags:
  - scientific-figures
  - bilingual-typesetting
  - text-correction
triggers:
  - 图内文字有拼写错误、符号遗漏，或需要按中英对照表制作双语版本。
  - 长标签需要换行、缩小、避让，且不能遮挡图形或破坏指示关系。
  - 需要可复核的图稿、标签核对记录和符合 output_contract 的 result.json。
inputs:
  - /input/case.json 与 /input/task.md
  - 原图（SVG 优先；位图需给出目标标签框）
  - 目标标签、准确替换文字或 zh/en 对照表、语言版本、字体要求
outputs:
  - figure.svg
  - figure.png
  - labels.json
  - font_report.json
  - result.json
---

# G04 中英文混排与字体排版

## 何时使用

科研图内标签有拼写错误、单位或科学符号缺失、中英文混排缺字，或需要按给定对照表输出中文、英文、中英双语版本。只处理给定文字与版式；不自行翻译、不增删科学限定语、不改数据几何、颜色、图例结构或指示关系。

## 输入与输出

输入：`/input/case.json`、`/input/task.md`；原图；`corrections`/`translations`/`glossary`（兼容 `old`/`new`、`before`/`after`、`zh`/`en`、`new_text`/`new_zh`/`new_en` 等键）；`language` 为 `zh`、`en` 或 `bilingual`；可选 `font.font_family`、`latin_font`、`cjk_font`、`min_font_pt`。

输出到 `/app/output`：`figure.svg`、`figure.png`、`labels.json`、`font_report.json`、`result.json`。`figure.png` 必须由最终 `figure.svg` 渲染，不能另行绘制。

## 执行流程

1. 读 `/input/case.json`、`task.md` 与契约。记录 `case_id`、语言、目标标签、准确文字、字体、最小字号、`output_contract` 的字段名与必需文件；先建验收清单，再处理图稿。
2. 核对文字与语言。逐条读取给定替换文本；`en` 只保留英文，`zh` 保留中文，`bilingual` 主行中文、次行英文。不得把英文模式改成中文；缺少某一语言时保留原文并如实记入 `uncertainty`，不要猜译。数字、单位、括号、标点与语言版本一起核对。
3. 核对科学符号。保真检查 U+2212 负号、希腊字母（α β γ Δ θ μ 等）、°C、μm、±、%、上下标与化学式。`^{...}`/`_{...}` 只转为 SVG `tspan` 的 `baseline-shift`，不得把 `−` 改成 `-`、`μm` 改成 `um`，也不得拆坏公式或单位。每个修订记录保存 `symbols_before`、`symbols_after` 与 `text_fidelity`。
4. 选择字体回退。用 fontTools 读取已安装字体的 cmap，按“请求字体 → 拉丁/希腊/符号覆盖字体 → 中文覆盖字体 → 通用 sans”构建 CSS 字体栈；例如 `Arial, 'Microsoft YaHei', sans-serif`。希腊字母和数学符号不能触发中文字体请求。记录实际字体、字体栈、已验证覆盖的字符、缺失码点或无法验证的字符；缺字时只报告，不伪造字形，不改写成拼音。
5. 排版。以画布或目标标签所在矩形容器计算可用宽度；英文按空格、中文按字符换行，行首避免闭合标点、行尾避免开启标点。双语时次行字号为主行的 0.82；放不下时按比例整体缩小到 `min_font_pt`，仍放不下则标记 `overflow_x`/`overflow_y`，不得截断文字或缩放整图。继承原 `text-anchor`，双语两行同锚点对齐；接近底边时只移动目标文本，不移动数据或非目标文字。出现文本重叠时优先只移动目标注释。
6. 保住非目标内容。修改前后对全部非文本元素（路径、折线、矩形、颜色、描边、变换、id）和非目标文本做哈希；只允许改目标 `<text>` 的文本、字体、字号、行距、锚点与位置。目标元素按 `id`、精确旧文本或给出的 `bbox` 定位；同一目标重复出现时只应用一次。
7. 写出并复核。写 `labels.json`（逐条 before/after、行数、字号、字体栈、bbox、容器、符号清单、覆盖率）、`font_report.json` 和 `result.json`；`result.json` 原样保留 `output_contract`，并补齐契约字段（如 `figure_svg`、`figure_png`、`labels`、`font_report`）、产物 sha256、`preservation`、`render`、`issues_summary` 与 `validation`。运行 `validate.py`，再重开 JSON 与 PNG 核对。

## 调用命令

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
python3 /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json
```

`validate.py` 检查：`output_contract` 原样与字段非空、必需文件、产物 sha256、精确文本与符号保真、非文本与非目标文本未变、文字在画布/容器内、目标文本无重叠、字体报告、PNG 宽高比与 DPI，并重新渲染最终 SVG 与 PNG 比对（可加 `--no-render-check` 跳过重渲染）。结构或内容错误退出 1。

## 失败处理与边界

- 找不到图稿：`status=empty`，不生成假图；`case.json` 不可读或位图缺依赖：`status=error`，退出 1。
- 目标未匹配：记录 `not_found`；位图缺少 bbox 时跳过并说明，不猜测坐标。
- 缺字或覆盖未知：保留原字符并标记，`status=partial`；不要用其他字符替代。
- 文字仍溢出或重叠：写入 `overflow_x`/`overflow_y` 或 `overlap_unresolved`，不得静默通过。
- 位图路径：按给定 bbox 采样原背景色与文字色后重绘，结果包在 `figure.svg` 包装层中；像素级字形无法与原图完全一致，需在 `uncertainty` 说明。
- fontTools cmap 只证明码点存在，不证明字形美观、连字或复杂文字整形；阿拉伯文、印度文整词整形不在范围内。

## 合成示例与自测

`examples/labels.xml` 与 `examples/case.json` 覆盖拼写修正和双语两行；`examples/symbols.xml` 与 `examples/symbols_case.json` 覆盖负号、希腊字母、上下标、窄框换行与底边避让。`.xml` 文件为 SVG 根元素，包内因此只含文本类扩展名。示例均为合成输入，不是正式案例答案。

```bash
python3 -X utf8 scripts/selftest.py
bash examples/repro.sh
```

自测只验证合成样例与独立校验器，不代表官方评分。
