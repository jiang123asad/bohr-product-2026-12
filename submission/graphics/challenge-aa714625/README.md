# S06 出版级导出与预检

需要把图导出为 SVG/PDF/TIFF/EPS/PNG，检查字体嵌入、DPI、色彩空间、SVG 合法性、PNG/SVG 一致性和元数据。

## 目录

```text
.
├── SKILL.md
├── SUBMISSION.md
├── GITHUB_URL.txt
├── README.md
├── references/
│   ├── method.md
│   ├── output-contract.md
│   └── failure-modes.md
├── scripts/
│   ├── figurekit.py       # 共享 SVG/渲染/结果契约工具
│   ├── run.py             # 主处理
│   ├── validate.py        # 独立校验（结构错误退出 1）
│   └── selftest.py        # 合成端到端自测
└── examples/              # 合成输入（文本文件）
```

## 快速开始

```bash
python3 scripts/run.py --input examples/case.json --out /tmp/out
python3 scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
python3 scripts/selftest.py
```

任务专用入口：`scripts/export_figure.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.pdf`、`figure.tiff`、`figure.eps`（若支持）、`figure.png`、`preflight.json`、`result.json`。

## 依赖

Python 3.10+；matplotlib、Pillow、PyMuPDF。EPS 由 matplotlib PS 后端生成，不需要 Ghostscript 写文件。

## 说明

- 公开作品链接：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/graphics/challenge-aa714625
- 合成示例只用于自测，不是官方 case 的答案；不要据此声称官方分数。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；预览在运行/自测时从 SVG 生成。
