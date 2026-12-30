# S01 XRD 双面板图稿自查与修复

按 `data.json` 核对并修复约定双面板模板 XRD 图稿包：峰位标注、样品名、PDF 标准卡片、
颜色一致性、坐标刻度、字号/上下标、文字重叠/压线/出界，并从修复后的 SVG 重导出
300 dpi 位图。实验曲线几何与正确的卡片竖线坐标保持不变。

## 目录

```text
.
├── SKILL.md
├── SUBMISSION.md
├── README.md
├── fix_figure.py              # 评测入口：fix_figure.py <图稿包目录> <输出目录>
├── references/
│   ├── method.md
│   ├── output-contract.md
│   └── failure-modes.md
├── scripts/
│   ├── fix_figure.py          # 入口分发：精确模板 -> template_fix；旧样例 -> run
│   ├── template_fix.py        # 精确双面板模板检查/修复引擎
│   ├── figurekit.py           # 共享 SVG/渲染/结果契约工具
│   ├── run.py                 # 旧版通用 XRD 检查流程（保留回归）
│   ├── validate.py            # 旧版结果结构校验
│   ├── selftest_template.py   # 精确模板端到端与幂等自测
│   └── selftest.py            # 旧版通用样例自测
└── examples/
    ├── template/              # 精确双面板合成样例（data.json、figure.svg、figure_clean.svg）
    └── case.json, data.json, figure.svg   # 旧版通用合成样例
```

## 快速开始

```bash
python -X utf8 fix_figure.py <图稿包目录> <输出目录>
python -X utf8 scripts/selftest_template.py
python -X utf8 scripts/selftest.py
```

旧版通用流程仍可单独运行：

```bash
python -X utf8 scripts/run.py --input examples/case.json --out /tmp/out
python -X utf8 scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

## 输出

- `figure.svg`：修复后的矢量图，保留画布尺寸、全部元素 id、曲线几何与文字元素数量。
- `figure.png`：从修复后的 SVG 重新渲染，300 dpi，带 dpi 元数据，像素宽度/dpi 匹配 `width_cm`。
- `issues.json`：JSON 数组，每项 `{element, problem, fix}`；PNG 问题 `element="figure.png"`。
- `result.json`：状态、产物 sha256、来源、变更记录、检查与验证摘要。

## 依赖

Python 3.10+；标准库 ElementTree/JSON。PNG 渲染优先 PyMuPDF，备用 cairosvg、
rsvg-convert、Inkscape；dpi 元数据写入使用 Pillow。

## 说明

- 合成示例只用于自测，不是官方 case 的答案；不要据此声称官方分数。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；预览在运行/自测时从 SVG 生成。
