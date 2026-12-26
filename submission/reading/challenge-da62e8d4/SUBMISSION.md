# SUBMISSION — 论文数值方法的运行与验算（challenge-da62e8d4）

作品：`numerical-method-reproduction` Skill（Bohr Product 2026-12，reading track，v2.0.0）。

## 好任务

论文数值方法复现与验算的核心难点不只是“把脚本跑起来”，而是同时回答四个可复核的问题：**找得齐**（论文声明的材料、代码、数据与参考指标是否逐项定位，缺失的原作者仓库或完整数据集是否如实登记而不被合成数据冒充）、**跑得对**（运行环境、随机种子、单线程设置及关键超参是否按论文复原，论文正文参数与候选代码默认参数是否一致）、**对得上**（实测数值是否在事前声明的容差内与论文参考值可比，而不是看结果后再调容差）、**讲得清**（不匹配究竟源于依赖缺失、运行报错、指标未输出、候选间参数/实现差异，还是共同偏离参考口径）。

本作品聚焦“参数/代码/指标验算与差异归因”闭环：真实隔离运行包内候选数值方法，原生解析输入目录中的论文 PDF/文本/CSV 材料，自动构建论文与候选代码的超参对齐表及复现核查清单，按事前容差完成验算与归因，并严格守住真实性边界——明确包内候选脚本是组织方验算试验而非原作者仓库、物理实验或全量 PMLB 复现，所有缺失原始数据与仓库均保留在 `missing` 中。

## 好作品

### 调用流程

```bash
SKILL_DIR=/skills/weekly-skill

# 1. 隔离运行候选数值代码、解析论文 PDF/CSV/文本参考值、构建 AST 参数对齐表与差异归因
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --timeout 120

# 2. 可选：阅读 /app/work/briefing.md 与原论文后，通过受保护的 --enrich 补充参数溯源或归因说明
#    （实测数值、误差、容差阈值与 pass/fail 判定受只读保护，不可篡改）
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --timeout 120 \
  --enrich /app/work/enrichment.json

# 3. 独立数值重算与结构契约校验（结果同步持久化回写至 result.json）
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

### 关键架构与分工

1. **真实隔离运行与环境快照（`scripts/run.py`）**：每个候选在每次全新重建的 `run-NN-<id>/` 目录中通过无 shell 的参数列表 `subprocess.run` 执行，固定 `PYTHONHASHSEED=0`、`OMP_NUM_THREADS=1`、`MKL_NUM_THREADS=1`（支持候选级 `env` 与 `timeout` 覆盖），完整记录命令、退出码、耗时、stdout/stderr 与 `importlib.metadata` 科学计算包版本快照（`environment.json`、`run-log.txt`）。
2. **原生 PDF/文本材料解析与参考值页码锚定（`scripts/reading_common.py` + `run.py`）**：通过 `PyMuPDF` → `pypdf` → `pdftotext` 多后端直接读取实际论文 PDF、Markdown、文本与 CSV 参考表，为参考指标自动补充或核对页码与原文短引定位，并将全部输入材料及 SHA-256 纳入 `sources` 与四维 `reproduction_checklist`。
3. **AST 论文-代码参数对齐表（`parameter-alignment.csv` & `result["parameter_alignment"]`）**：静态解析候选 Python/R/Julia 代码中的字面量常量、循环步数与函数默认参数，与论文明确给出的参数及案例试验配置逐项对齐，严格区分 `paper_explicit`（论文明确给出）、`trial_configured`（试验配置）与 `code_inferred`（从代码推断）三类来源，并将检测到的具体参数差异直接注入 `implementation_or_parameter_difference` 归因细节。
4. **事前容差比较与安全候选参考作用域**：支持 `relative`、`absolute`、`percent` 三类事前容差（零参考值下相对误差明确记 `null`、`relative_error_defined=false`）；候选级 `reference` 精确覆盖同名指标且不会把仅属于其他候选的指标强加为伪 `not_reported`；非零退出或超时进程即使打印数值也绝不计入 `pass`。
5. **统一契约与防篡改独立校验（`scripts/validate.py`）**：完整输出统一外层字段（`case_id`、`result`、`evidence`、`status`、`uncertainties`），完整复制并非空映射 `output_contract` 别名（如 `reproduction`、`runs`、`results`、`parameters`）；`validate.py` 独立重算 `abs_error`、`rel_error`、`limit` 与分级不变量（仅全部指标通过且全部候选正常运行才评 `reproduced` / `status: ok`）。方法设计借鉴（仅借鉴工程思想，零代码复制）：[ESSS/pytest-regressions](https://github.com/ESSS/pytest-regressions) 与 [paperswithcode/releasing-research-code](https://github.com/paperswithcode/releasing-research-code)。

## 好效果

**没有在本地运行平台正式案例，因此不编造或声称任何官方基准分数或相对基础 Agent 的分数增益。** 正式案例对照由平台统一评测生成。

本地合成端到端自测 `python -B scripts/selftest.py`（均标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`）全部通过（`SELF-TEST PASS`）：

| 验证场景 | 实测结果 |
|---|---|
| 双候选 Euler 基准（`dt=0.1` vs `dt=0.2`） | A（`0.348678`）在 `0.01` 绝对容差内 `pass`；B（`0.32768`）`fail`，自动定位 `dt`/`steps` 参数差异并归因 `deviation_beyond_tolerance` + `implementation_or_parameter_difference`，分级 `partially_reproduced`（`partial`） |
| 单候选完全复现与无代码缺失分支 | A-only 评 `reproduced`（`status: ok`）；无代码评 `not_attempted`（`status: partial`）并将代码与原始仓库记入 `missing` |
| CSV 参考表、环境变量覆盖与脏目录隔离 | 正确读取 CSV 绝对容差与 `OMP_NUM_THREADS=2` 子进程生效环境；复用工作目录不残留前次 `metrics.json` |
| 崩溃进程拦截与歧义指标保护 | 打印目标值后非零退出的进程判 `failed` / `not_reported`；同时存在 `train_rmse` 与 `test_rmse` 时拒绝猜测 |
| 候选独立目标集、百分比容差与零参考值 | 不同候选各自声明专属 `reference` 时不产生伪 `not_reported`（`reproduced`/`ok`）；单指标容差覆盖保留候选已输出的其他全局指标；零参考值相对误差记 `null` 且非零实测判 `fail` |
| AST 参数对齐、契约非空映射与防篡改校验 | 自动对齐论文与代码的 `dt=0.1`；`output_contract` 别名（如 `reproduction`）与自定义键 0 空值；人为篡改 `abs_error=99.0` 被 `validate.py` 以 `exit 1` 拦截 |

**已知限制**：只运行输入提供的候选代码，不从零重实现未知算法；单次固定种子运行不替代多随机种子统计显著性检验；环境快照记录当前运行态但不等同容器锁文件；参数差异归因为可核验相关性证据而非受控反事实证明。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/challenge-da62e8d4
