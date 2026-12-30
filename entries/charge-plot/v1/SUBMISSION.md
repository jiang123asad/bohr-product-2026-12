# 提交说明：S02 电池充放电与循环性能图

## 好任务

**适用对象与场景**：电池/半电池测试记录（CSV 长表）与作图配置（JSON）已给定，需要生成论文级、可编辑、可复核的充放电曲线与循环性能图，并核对比容量、库仑效率、容量保持率、循环号和单位。典型输入是可变列名、`(mAh)`/`/mAh`/`[Ah]`/`/mA.h`、`V`/`mV`、`A`/`mA`，单个容量列（每工步归零）或充/放双容量列（每圈归零累计），可能缺圈、缺半圈或含静置段。

**期望产出**：`figure.svg`（保留 `<text>`，带 `chg-<n>`/`dchg-<n>`/`cyclabel-<n>`/`retention`/`ce` 等 gid）、`figure.png` 预览、`figure_info.json`、`issues.json`、`anomalies.csv`、`output_contract_check.json` 与统一约定的 `result.json`。

**明确不处理**：多温度/多倍率自动分组、逐点增量容量、仪器私有二进制格式、电化学模型拟合。缺失数据不补造；不擅自改变配置指定的保持率基准、容量类型或 CE 定义。

**为什么值得做**：这类图的关键不在“画出来”，而在“口径一致、可回查、对缺失诚实”。把工步识别、单位换算、CC+CV 拼接、指标口径、轴范围/gid 契约和异常台账固化为一次性可运行脚本，才能在不同测试记录间稳定复用。

## 好作品

- **入口**：`SKILL.md` 说明完整规则；`plot_cycles.py`（包根目录与 `scripts/`）实现 `python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>`；`scripts/run.py` 兼容旧版 `--input case.json --out`。
- **分工**：`scripts/engine.py` 负责列名/工步识别、容量与电压单位换算、CC+CV 拼接、CE/保持率计算、双面板渲染与契约审计；`figurekit.py` 提供 SVG/PNG/哈希/契约工具；`validate.py` 独立重算不变量并检查 gid、轴标题、字号、宽度与产物哈希；`selftest.py` 做端到端回归；`examples/` 提供合成样例与复现脚本。
- **主要规则**：工步优先、无工步按电流符号（放电负、静置 0）；静置剔除；单列按工步重置偏移、双列按圈累计；曲线统一从 0 比容量起，递减剩余容量自动镜像；每圈取半圈最大比容量；CE 与保持率仅在充放电均有效时计算，半圈缺失写 null 且不画点；缺圈留缺口；无质量降级为 mAh。
- **图稿**：`svg.fonttype='none'`、Arial 优先、正文 5–7 pt、线性轴；面板 (a) 电压-比容量，面板 (b) 容量、CE 与保持率；轴范围、刻度、图例、圈号直接标注与保持率标注均显式设置；不存在的圈不残留标注。
- **自检**：`output_contract_check.json` 逐字段映射并保留原契约；`anomalies.csv` 单列异常（类别/严重度/圈号/计数/详情/动作）；`result.json` 记录产物 sha256 与 validation。
- **可复用**：合成样例覆盖双列、缺圈、半圈、Rest、mV、中文列名、Ah/g、单列 CC+CV、无工步电流判别、无质量降级与缺容量错误路径。

## 好效果

**实际运行过的验证**（均为本包合成样例，不代表平台评测）：

```text
python -X utf8 scripts/selftest.py
SELF-TEST PASS

python -X utf8 examples/reproduce.py
OFFICIAL SYNTHETIC REPRODUCE PASS
```

- 旧版样例 `examples/test.csv`：39 个有效圈（缺 21），2 mg 活性物质，首圈放电 1425 mAh g⁻¹，40 圈保持率 92.2%，`status=ok`，`validate.py` 0 错误。
- 挑战契约合成样例：6 圈中缺第 4 圈、第 5 圈仅充电；得到 5 个有效圈、4 个完整圈；第 6 圈保持率 83.3%，CE 均值约 90.23%；`figure.svg` 含 16 个必需 gid，且不含 `chg-4`/`dchg-4`/`cyclabel-4`/`dchg-5`；`output_contract_check.json` 的 6 个字段全部映射。
- 变体测试：单列 CC+CV 拼接得到充电 1000 mAh g⁻¹、放电 900 mAh g⁻¹、`charge/discharge` CE 111.11%；无工步电流判别得到 250/200 mAh g⁻¹、CE 80%，电流为 0 的静置行被剔除；中文列名 + `Ah` + `mV` + 质量 `g` 得到 1.0/0.9 mAh g⁻¹、CE 90%，不存在的目标圈保持率为 null。

**仍有限制**：假设容量列在每工步/每圈内是累计容量；逐点增量容量需先转换；不做多温度/多倍率自动拆分；不做参比电极换算；不做异常点剔除。未接入平台评测，因此不声称任何平台分数。
