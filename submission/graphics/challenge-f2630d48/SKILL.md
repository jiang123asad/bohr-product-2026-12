---
name: bilingual-text-typesetting
description: "G04 中英文混排与字体排版：图内文字有拼写错误、中英文混排缺字体、出现豆腐块，或双语标注需要两行排版。"
version: 1.0.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - 图内文字有拼写错误、中英文混排缺字体、出现豆腐块，或双语标注需要两行排版。
  - 科研图稿批量生产
  - 需要可复现的确定性基线 + 不确定度报告
inputs:
  - case.json
  - 图稿包/数据文件（见下文）
outputs:
  - figure.svg
  - figure.png
  - result.json
---

# G04 中英文混排与字体排版

## 何时使用

图内文字有拼写错误、中英文混排缺字体、出现豆腐块，或双语标注需要两行排版。

## 输入

`labels.svg`/图稿包 + `corrections`/`glossary` + 语言模式（zh/en/bilingual）。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```



## 输出

`figure.svg`、`figure.png`、`labels.json`、`font_report.json`、`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 文本与语言
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 文本与语言
- 读取 `corrections`（错→对）、`glossary`（术语表）、`language`=`zh|en|bilingual`。
- 英文模式移除中文；中文模式保留中文；双语模式主行中文、次行英文，次行字号为主行的 0.82。
- 支持 `^{}`/`_{}` 上下标标记，转为 SVG tspan baseline-shift；不把化学式/单位符号当普通文本拆散。

### 字体发现与覆盖
- 扫描系统字体文件，用 fontTools 读取 cmap，建立“字符 → 字体”覆盖表。
- 按请求字体 → 覆盖字体 → 通用 sans 的顺序选择；记录每个文本实际使用的字体和缺失码点。
- 字体不存在时保留原名并标记，不把字体名替换成不存在的族。
- 混排文本优先选择同时覆盖中英文的字体（本机为 DengXian）；找不到时按 run 分段回退，并报告可能的字形差异。

### 排版
- 按容器宽度换行；最小字号 `min_pt` 保护；双语两行整体参与 bbox 计算。
- 重叠检测只移动目标注释文本，不移动数据、图例或轴标题。
- 非文本元素哈希前后必须一致。

### 输出
- `labels.json` 记录原文、修订文、语言、字体、字号、行数、状态。
- `font_report.json` 记录请求字体、实际字体、覆盖码点、缺失码点。

## 修复规则

- 只修文本内容、字体、字号、行距、对齐和目标文本位置。
- 术语替换按 glossary 精确匹配；不做语义改写。
- 不删除公式/单位符号；上下标保持语义。
- 字体无法覆盖的字符不改写成拼音或英文，只标记。

## 失败处理

- 字体扫描失败：使用内置 DejaVu Sans，`status=partial`，记录 coverage unknown。
- 文本溢出容器：逐级缩小到 `min_pt`，仍溢出则标记。
- 双语行高超出画布：只调整目标文本框位置，不缩放整图。
- 非文本哈希变化：`validate.py` 退出 1。

## 边界与限制

fontTools cmap 只能判断码点覆盖，不能判断字形美观/连字；复杂阿拉伯文/印度文整词整形不在范围内。

## 依赖

Python 3.10+；fontTools（字体 cmap）；Pillow（栅格降级）。字体发现为本机扫描，跨机器结果可能不同。

## 合成示例

`examples/labels.svg` 含 `Temperatrue` 拼写错误与中英文混排；自测断言输出含 `温度`、`Temperature`、`处理样品`，不含 `Temperatrue`；纯英文模式不泄漏中文。3/3 修订应用，字体覆盖已知为真，`status=ok`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
