# 复现命令（合成示例）

所有示例均为合成数据，明确标注 `SYNTHETIC EXAMPLE - NOT A FORMAL CASE ANSWER`，只用于自测，不代表正式案例结果。二进制 TIFF 在运行时生成，不随包提交。

## 1. 平台契约示例（`make_figure.py`）

PowerShell（在包根目录执行）：

```powershell
$case = Join-Path $env:TEMP "s03_case"
$out = Join-Path $env:TEMP "s03_out"
python -X utf8 -B examples/make_synthetic_case.py $case
python -X utf8 -B make_figure.py $case $out
python -X utf8 -B scripts/validate.py --input $case --out $out
Get-Content (Join-Path $out "figure_info.json")
```

bash：

```bash
python -X utf8 -B examples/make_synthetic_case.py examples/synthetic_case
python -X utf8 -B make_figure.py examples/synthetic_case /tmp/panel_out
python -X utf8 -B scripts/validate.py --input examples/synthetic_case --out /tmp/panel_out
cat /tmp/panel_out/figure_info.json
```

生成内容：`figure.json`（`width_cm=17.1`，`Control`/`siRNA`）、`ctrl.ome.tif`（108 nm/px、12 bit、DAPI 461/GFP 509/RFP 610）、`sirna.tif + sirna.json`（0.2 µm/px、12 bit、页序 RFP/DAPI/GFP、lower-case 键）。

预期：

- `make_figure.py` 退出 0，打印 `status=ok`、`samples=2`、`channels=3`、`merge=true`、`scale_bars=2`。
- 输出目录含 `figure.svg`、`figure.pdf`、`figure.png`（300 dpi）、`figure_info.json`、`figure_report.json`、`result.json`。
- 列顺序 DAPI/GFP/RFP/Merge；Control 比例尺为 `2 µm`，siRNA 为 `5 µm`；同通道范围跨样品相同。
- `validate.py` 退出 0，`validation.json` 中 `ok=true`、`errors=0`。

## 2. 旧通用示例（`scripts/run.py`）

```bash
python -X utf8 -B examples/make_demo_tiff.py
python -X utf8 -B scripts/run.py --input examples/case.json --out /tmp/legacy_out
python -X utf8 -B scripts/validate.py --input examples/case.json \
  --result /tmp/legacy_out/result.json --report /tmp/legacy_out/validation.json
```

预期：`run.py` 退出 0 并写出 `figure.svg`、`figure.png`、`panel_report.json`、`result.json`；`validate.py` 退出 0；`result.json` 含 `contract_selfcheck` 以及独立的 `issues`/`uncertainty`/`missing` 列表。

## 3. 全量自测

```bash
python -X utf8 -B scripts/selftest.py
```

预期最后一行：`SELF-TEST PASS`。覆盖旧入口与契约入口的正常、单通道、四波段、契约自检、缺像素尺寸、缺通道/默认位深等合成场景。
