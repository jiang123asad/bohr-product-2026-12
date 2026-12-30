# S04 样本量、误差棒与统计标注

分组柱状图需要核对每组 n、误差棒类型（SD/SEM/CI95）、柱高、散点和显著性，且不能臆造原始数据。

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

任务专用入口：`scripts/plot_grouped.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.png`、`stats.json`、`issues.json`、`result.json`。

## 依赖

Python 3.10+；matplotlib、numpy；scipy 可选（t 分布、Welch 检验），缺失时用正态近似。

## 说明

- 公开作品链接：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/graphics/challenge-c4f793cd
- 合成示例只用于自测，不是官方 case 的答案；不要据此声称官方分数。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；预览在运行/自测时从 SVG 生成。
