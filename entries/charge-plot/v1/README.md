# S02 电池充放电/循环性能图

从电池测试 CSV 与 JSON 配置生成可编辑、可复核的充放电与循环性能图。支持挑战契约的 `width_cm`、`cycles`、`retention_of`、单/双容量列、CC+CV 拼接、缺失圈/半圈，以及旧版 `case.json` 路径。

## 目录

```text
.
├── SKILL.md                     # Skill 入口与完整规则
├── SUBMISSION.md                # 好任务 / 好作品 / 好效果
├── README.md
├── plot_cycles.py               # 包根目录评测入口包装
├── examples/
│   ├── synthetic_official.csv   # 挑战契约合成样例（双列/缺圈/半圈/Rest/mV）
│   ├── config_official.json
│   ├── case_official.json
│   ├── expected_official.json
│   ├── reproduce.py             # 一键复现与断言
│   ├── test.csv                 # 旧版回归合成样例
│   ├── config.json
│   └── case.json
├── references/
│   ├── method.md
│   ├── output-contract.md
│   └── failure-modes.md
└── scripts/
    ├── engine.py                # 解析、归一化、指标、绘图、契约审计
    ├── figurekit.py             # 共享 SVG/PNG/结果契约工具
    ├── run.py                   # 主流程与 CLI
    ├── plot_cycles.py           # 任务入口
    ├── validate.py              # 独立校验（结构错误退出 1）
    └── selftest.py              # 端到端合成自测
```

## 快速开始

```bash
# 平台入口：数据.csv 要求.json 输出目录
python -X utf8 plot_cycles.py examples/synthetic_official.csv examples/config_official.json /tmp/charge-out

# 也可从 scripts/ 调用
python -X utf8 scripts/plot_cycles.py examples/synthetic_official.csv examples/config_official.json /tmp/charge-out

# 旧版 case.json
python -X utf8 scripts/run.py --input examples/case.json --out /tmp/charge-out-legacy

# 独立校验
python -X utf8 scripts/validate.py --input examples/case.json \
  --result /tmp/charge-out-legacy/result.json --report /tmp/charge-out-legacy/validation.json

# 合成自测与挑战契约复现
python -X utf8 scripts/selftest.py
python -X utf8 examples/reproduce.py
```

## 输出

`figure.svg`、`figure.png`、`figure_info.json`、`issues.json`、`anomalies.csv`、`output_contract_check.json`、`result.json`；运行 `validate.py` 时另有 `validation.json`。

目标 `gid`：`chg-<n>`、`dchg-<n>`、`cyclabel-<n>`、可选 `cyclead-<n>`、`retention`、`ce`。

## 关键规则

- 工步优先；无工步时按电流正负（放电负、静置 0）。
- 静置段严格剔除；CC+CV 按工步偏移拼接，统一从 0 比容量起。
- 比容量 = 容量(mAh) / 活性质量(g)；无质量则降级 mAh。
- CE 与保持率只使用配置口径，半圈不完整时写 null 并跳过数据点。
- 缺圈/半圈不插值、不补点；异常单列到 `anomalies.csv` 与 `issues.json`。

## 依赖

Python 3.10+；`matplotlib`、`numpy`。PNG 预览优先使用 PyMuPDF（`fitz`），不可用时仍输出 SVG。字体优先 Arial，缺失时回退到同度量/无衬线字体并在环境中自动选择。

## 说明

- 所有示例均为合成数据，只用于自测与复现，不是正式案例答案。
- 本包不含 PNG/PDF/TIFF 等二进制样例；预览由最终 SVG 在运行时生成。
- 未接入平台评测；不包含任何评测分数或凭证。
