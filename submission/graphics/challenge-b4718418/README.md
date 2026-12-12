# S03 荧光多通道面板与比例尺

荧光 TIFF/OME 图需要拼多通道面板，统一亮度/对比度/LUT，添加面板编号和物理比例尺。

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
python3 examples/make_demo_tiff.py
python3 scripts/run.py --input examples/case.json --out /tmp/out
python3 scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
python3 scripts/selftest.py
```

任务专用入口：`scripts/render_panels.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.png`、`panel_report.json`、`result.json`。

## 依赖

Python 3.10+；Pillow、numpy、matplotlib；TIFF 读取依赖 Pillow。PNG 渲染需要 PyMuPDF 等。

## 说明

- 公开作品链接：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/graphics/challenge-b4718418
- 合成示例只用于自测，不是官方 case 的答案；不要据此声称官方分数。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；预览在运行/自测时从 SVG 生成。
