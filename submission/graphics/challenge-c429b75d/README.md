# S05 位图数据复原与可编辑重建

只有论文截图/位图，需要恢复曲线、柱、散点的数值，输出可编辑 SVG 与 CSV，并标注不确定点。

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
python3 examples/make_demo_plot.py
python3 scripts/run.py --input examples/case.json --out /tmp/out
python3 scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
python3 scripts/selftest.py
```

任务专用入口：`scripts/digitize_plot.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.png`、`digitized.csv`、`digitization_report.json`、`result.json`。

## 依赖

Python 3.10+；Pillow、numpy、scipy（ndimage）、matplotlib。PNG 渲染需要 PyMuPDF 等。

## 说明

- 公开作品链接：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/graphics/challenge-c429b75d
- 合成示例只用于自测，不是官方 case 的答案；不要据此声称官方分数。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；预览在运行/自测时从 SVG 生成。
