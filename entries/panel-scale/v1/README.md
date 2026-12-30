# S03 荧光显微组图与比例尺

读取 16 位灰度荧光 TIFF 的 OME-XML / 同名 JSON 元数据，按发射波长升序排布通道列，统一同通道显示范围，按波长波段伪彩合成 `Merge`，按实际像素尺寸绘制 `1/2/5 × 10^n` 比例尺，并输出可编辑 SVG、PDF、300 dpi PNG 与精确 `figure_info.json`。

## 目录

```text
.
├── SKILL.md
├── SUBMISSION.md
├── README.md
├── make_figure.py              # 平台契约入口：make_figure.py <输入目录> <输出目录>
├── references/
│   ├── method.md               # 元数据/范围/Merge/比例尺/版面算法与校验公式
│   ├── output-contract.md      # 产物、figure_info 精确结构、gid、result.json 自检
│   └── failure-modes.md        # 异常 / 不确定 / 缺失三列及降级规则
├── scripts/
│   ├── panelmeta.py            # 共享解析与换算（TIFF/OME/JSON、波段、比例尺）
│   ├── figurekit.py            # 共享结果契约/SVG 几何/渲染工具
│   ├── run.py                  # 旧通用面板报告入口
│   ├── render_panels.py        # 旧入口包装
│   ├── validate.py             # 独立校验（契约模式 + 旧模式；结构错误退出 1）
│   └── selftest.py             # 合成端到端自测
└── examples/                   # 合成输入（文本），TIFF 运行时生成
    ├── case.json
    ├── metadata.json
    ├── make_demo_tiff.py
    ├── make_synthetic_case.py
    └── reproduce.md
```

## 快速开始

契约入口（平台评测调用方式）：

```bash
python -X utf8 examples/make_synthetic_case.py _s03_case
python -X utf8 make_figure.py _s03_case _s03_out
python -X utf8 scripts/validate.py --input _s03_case --out _s03_out
python -X utf8 -B scripts/selftest.py
```

旧通用入口：

```bash
python -X utf8 examples/make_demo_tiff.py
python -X utf8 scripts/run.py --input examples/case.json --out _legacy_out
python -X utf8 scripts/validate.py --input examples/case.json \
  --result _legacy_out/result.json --report _legacy_out/validation.json
```

生成的 `_s03_case` / `_s03_out` / `_legacy_out` 与 `examples/stack.tif` 仅用于本地复现，提交前可删除。

## 输出

契约入口写出：`figure.svg`、`figure.pdf`、`figure.png`（300 dpi）、`figure_info.json`、`figure_report.json`、`result.json`。

旧入口写出：`figure.svg`、`figure.png`、`panel_report.json`、`result.json`。

## 校验内容

```bash
python -X utf8 scripts/validate.py --input <输入目录或 figure.json> --out <输出目录>
```

- `figure_info.json` 精确结构、像素尺寸换算、位深、同通道跨样品范围一致、`display_min ≤ 中位数` 与 `display_max ≥ 99 百分位`（从源像素重算）。
- SVG `gid` 齐全唯一、面板宽高比误差 `< 1%`、同列/同行对齐与行列间距一致、文字 6–8 pt。
- 比例尺长度换算与 SVG 实测误差 `< 1%`、占比 8%–40%、`1/2/5×10^n`、单位 `µm`/`nm`（禁 `um`）。
- 单通道灰度映射、Merge 波段色与通道相加、嵌入位图分辨率与方向。
- `figure.png` 300 dpi/物理宽度、`figure.pdf` 有效性。
- `output_contract` 原样保留与逐键自检；`issues`/`uncertainty`/`missing` 三列分离。

## 依赖

- `make_figure.py`：Python 3.10+、`numpy`、`matplotlib`、`Pillow`；不使用 `tifffile` 与 `scikit-image`，也不需要 PyMuPDF（SVG/PDF/PNG 由同一 matplotlib 图直接导出）。
- 旧 `scripts/run.py` 的 PNG 预览渲染链：PyMuPDF → cairosvg → rsvg-convert → inkscape（可选依赖，缺失时如实失败）。
- `scripts/validate.py`：标准库 + Pillow/numpy/matplotlib 语义；PyMuPDF 仅用于可选 PDF 页数检查。

## 说明

- 合成示例只用于自测，明确标注 `SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER`，不代表正式案例结果。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；位图在运行/自测时生成，不进入提交包。
- 修改解析规则、波段表、比例尺选择或版式参数后，请重跑 `scripts/selftest.py` 并保留版本号。
