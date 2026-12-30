# G01 系列图版式与风格统一

同一论文或研究汇报的多张系列图需要统一画布、字体、字号、线宽、配色、坐标轴风格与面板编号，同时不得改动数据；新增或替换一张图稿时继续沿用已确认的素材对应关系与样式规则。

## 目录

```text
.
├── SKILL.md
├── SUBMISSION.md
├── README.md
├── references/
│   ├── method.md
│   ├── output-contract.md
│   └── failure-modes.md
├── scripts/
│   ├── figurekit.py       # 共享 SVG/渲染/结果契约工具
│   ├── run.py             # 主处理
│   ├── validate.py        # 独立校验（结构错误退出 1）
│   └── selftest.py        # 合成端到端自测（正常样例 + 边界契约）
└── examples/              # 合成输入（文本 SVG/JSON/CSV）
    ├── case.json
    ├── fig1.svg
    ├── fig2.svg
    ├── synthetic_a.csv
    └── synthetic_b.csv
```

## 快速开始

```bash
python3 scripts/run.py --input examples/case.json --out /tmp/out
python3 scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
python3 scripts/selftest.py
```

## 输出

`figures/<name>.svg|png`（多图，单图另有 `figure.svg` / `figure.png` 别名），`style.json`，`style_report.json`，`issues.json`，`result.json`。

- `style.json`：可继续复用的画布、字体栈、分角色字号、分角色线宽、配色、面板编号格式、导出 DPI、颜色映射与复用规则。
- `style_report.json`：逐图逐元素变更、角色判定依据、数据几何哈希、逐图证据与跨图一致性汇总。
- `issues.json`：`fixed` 已修复问题与 `anomalies` 异常单列（带 `flagged`/`unresolved`）。
- `result.json`：满足 `output_contract` 的字段（`figure_svg`/`figure_png` 列表、`style_config`、`style_report`、`issues`）、`contract_compliance` 类型自检、产物 sha256、逐图 `evidence`。

## 校验内容

`validate.py` 检查：契约原样与字段/类型、全部产物存在与 sha256、SVG 可解析与画布一致、数据几何前后一致、每个文本角色与线宽角色的实测值、面板编号唯一性、PNG 尺寸/DPI/非空白、`issues` 与 `anomalies` 分列、每张图 evidence 齐全。结构错误退出 1，告警不退出。

## 依赖

Python 3.10+；标准库 `xml.etree.ElementTree`。PNG 渲染可选 PyMuPDF/cairosvg/rsvg-convert/Inkscape，缺失时降级为仅 SVG。

## 说明

- 合成示例只用于自测，不是官方 case 的答案；不要据此声称官方分数。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；预览在运行/自测时从 SVG 生成。
- 公开链接以提交根目录的 `GITHUB_URL.txt` 为准。
