# SUBMISSION — 数值方法复现与差异归因

作品：`numerical-method-reproduction` Skill（`challenge-da62e8d4`，Bohr Product 2026-12）。

## 好任务

论文复现的失败很少是“跑不起来”这么简单，而是：

- 不知道跑的是哪份代码、哪个 commit、哪组参数；
- 环境、随机种子、线程数没有记录，结果对不上时无法排除机器差异；
- 容差是看到结果之后才定的，或者根本没有容差；
- 只报“复现成功/失败”，不把差异拆成环境、依赖、参数、数据、实现或论文描述不足；
- 原始数据/仓库缺失时，用合成数据补上，冒充满分复现。

本任务值得做，因为“可复现”不是一句结论，而是一条可重跑的证据链：命令、环境、
参数、日志、指标、容差、归因，每一环都能被第三方核对。组织方也明确说明：包内试验
不是原作者代码/物理实验/全量 PMLB 复现，缺失的原始数据/仓库必须保留为缺失。

## 好作品

### 用法

```bash
python /skills/weekly-skill/scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work --timeout 120
python /skills/weekly-skill/scripts/validate.py --input /input --result /app/output/result.json
```

### 关键设计

- **真的运行**：每个 candidate 用 `subprocess.run`（列表参数、无 shell）在每次重新创建的
  `run-NN-id/` 目录运行，带超时、`PYTHONHASHSEED=0`、单线程默认值、可选 per-candidate
  env；记录 exit code、耗时、stdout/stderr、命令与实际生效的关键环境变量，旧 JSON/CSV
  不会污染下一次运行。
- **候选发现**：优先 `case.candidates`；否则扫描 `/input` 的 `.py/.R/.jl`，最多 6 个。
  缺失路径/代码 → `not_attempted`，不伪造运行。
- **指标解析**：stdout `key=value`/`key: value`、JSON（递归展平）、CSV
  `metric,value`；首个值优先，排除 NaN/inf，精确或唯一后缀匹配，不在
  `train_rmse`/`test_rmse` 间按顺序猜测；解析不到 → `ran_no_metrics` /
  `not_reported`，不填 0。失败进程打印的目标值仅用于诊断，不能算 pass。
- **事前容差**：参考值来自 case/CSV/正文模式，每条保留自己的 `tolerance` 与
  `tolerance_type`（relative 默认，absolute 与 percent 可选）；candidate 级参考值只覆盖同名
  全局指标，其余指标继续比较，输出明确的误差和绝对阈值 `limit`；运行后不改容差。
  参考值为 0 时相对误差记 `null`，不以任意 epsilon 构造巨大比值。
- **环境快照**：Python 版本/路径、平台、CPU、cwd、相关环境变量、包版本
  （`importlib.metadata`，不 import 重型包）。明确“快照不是容器”。
- **差异归因**：`missing_dependency`、`timeout`、`missing_file_or_command`、
  `runtime_error`、`metric_not_reported`、`deviation_beyond_tolerance`、
  `implementation_or_parameter_difference`、`shared_deviation_from_reference`；
  每条带 confidence，明确是假设而非因果证明。
- **分级结论**：`reproduced` / `partially_reproduced` / `not_reproduced` /
  `not_attempted`；只有 `reproduced` 才 `status: ok`。
- **缺失保留**：无 candidate/无参考值/无原始数据/无仓库 → 写进 `missing`；组织方合成
  试验不被说成原作者代码或全量 PMLB 复现。

### 适用条件

适用于有候选实现、论文参考指标与事前容差的数值复现/参数验算任务。不适用于从零重写
方法、没有代码/数据的“复现”、GPU 驱动级复现，或要求统计显著性的多次重复实验。

## 好效果

平台公开最佳为 **74.0**（attempt `159842`，2026-12-14 快照；作者排名 1/56，
单次排名 1/348，与他人并列）。本轮 1.2.0 新增修复尚未平台复评，不能预先声称增益。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 两个合成 Euler 候选 | A `dt=0.1` → `0.348678`；B `dt=0.2` → `0.32768` |
| 参考值/容差 | `y_final=0.348678`，absolute tolerance `0.01` |
| A | comparison `pass`，abs error `0.0` |
| B | comparison `fail`，abs error `0.020998` |
| B 归因 | `deviation_beyond_tolerance` + `implementation_or_parameter_difference` |
| 分级 | `partially_reproduced`，`status: partial` |
| 环境快照 | Python/platform/CPU/packages 均记录 |
| A-only 分支 | `reproduced`，`status: ok` |
| 无代码分支 | `not_attempted`，`status: partial`，`missing` 记录实现缺失 |
| 独立校验 `validate.py` | `ok: true`，0 errors，并回写 `result.validation` |
| 扩展合成回归 | CSV 参考/指标、absolute tolerance、候选级参考、timeout/env、重复 work、失败进程、重复/歧义指标均通过 |
| 决赛强化回归 | 单参考对象、候选覆盖且保留其他全局指标、百分比容差、零参考值相对误差 `null` 均通过 |
| 负例校验 | 篡改 `abs_error=99` 后 validate exit 1，不能伪造通过 |
| `output_contract` | 原样保留，`candidates/comparison/reproduction/environment` 可识别键填充 |
| 示例 mini case | 2 candidates，A pass / B fail，partial，0 errors |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 往往能“跑一下”，但容易漏掉环境/种子、把默认参数当论文参数、看到偏差后
才定容差、或把一次偏差直接归因为“论文错了”。本 Skill 把命令、环境、参数、容差、
日志、比较和归因固定成结构化产物，并把“合成试验≠原作者复现”写成明确边界。差异在
合成例上可复现；正式案例上的幅度未知，需平台白板对照确认。

### GitHub 方法参考（真实检索；只借鉴做法，不复制代码）

1. https://github.com/ESSS/pytest-regressions —— 将数值表与事前保存的 expected data 对照；
   本题对应落实为固定 Euler 主结果、每项显式容差/阈值，以及 CSV、失败进程、重复与歧义指标的合成回归。
2. https://github.com/paperswithcode/releasing-research-code —— 结果表应配精确复现命令并说明依赖；
   本题对应落实为命令、参数、实际子进程关键环境、日志和比较表共同留痕，而非只报一个“成功”。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`mini_candidate_a.py`、`mini_candidate_b.py`、
  `mini_paper.txt`、`examples/expected.md`
- 版本：1.2.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/challenge-da62e8d4
