# G01 系列图版式与风格统一

同一论文的多张系列图需要统一画布、字体、字号、线宽、配色与面板编号，同时不得改动数据。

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



## 输出

`figure.svg`/`figure.png`（单图）或 `figures/<name>.svg|png`（多图），`style.json`，`style_report.json`，`result.json`。

## 依赖

Python 3.10+；标准库 `xml.etree.ElementTree`。PNG 渲染可选 PyMuPDF/cairosvg/rsvg-convert/Inkscape，缺失时降级为仅 SVG。

## 说明

- 公开作品链接：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/graphics/challenge-c6011c12
- 合成示例只用于自测，不是官方 case 的答案；不要据此声称官方分数。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；预览在运行/自测时从 SVG 生成。
