# 五题决赛强化、验证与提交记录

日期：2026-12-14（Asia/Shanghai）
仓库：https://github.com/jiang123asad/bohr-product-2026-12

## 范围与决策

本轮仅处理按最新公开作者排名、分数次序选出的五题，不扩展到 Q1 或其他挑战。公开排名按每位作者的最佳最终 attempt 排序， attempt 排名仅作辅助证据。快照见 [rank_top10.json](evidence/rank_top10.json)。

| 挑战 | 历史最佳最终分 / attempt | 公开作者排名 | 本轮平台动作 |
|---|---:|---:|---|
| `challenge-0000dcf9` | 100 / `159849` | 1/32 | 稳健性版提交 `161966`，异步评分中 |
| `challenge-da62e8d4` | 74 / `159842` | 1/56 | 1.2.0 提交 `161967`，异步评分中 |
| `challenge-44dab433` | 81.8 / `159170` | 3/33 | 五次配额已用尽，仅本地/GitHub 增强 |
| `challenge-cf1995b5` | 81.6667 / `159848` | 4/47 | 1.2.0 提交 `161969`，异步评分中 |
| `challenge-0467f5db` | 80 / `157156` | 4/47 | 五次配额已用尽，仅本地/GitHub 增强 |

G03 满分后的再次提交用于验证可复现稳健性修复，不存在高于 100 的分数空间。防御编辑最近一次历史提交 `159839=80.83` 未超过最佳 81.8；覆盖率题后续四次 78、77.6667、78.3333、77.6667 均未超过首轮 80。这些较低分不称为改进，也不用于反推未公开的失分原因。

## 实质强化

### G03：局部修改与版本保真

修复保护 ID 归一化、顶层 `base_version`、版本文件名碰撞、CRLF 原字节、无关 inline CSS/`!important` 保留、path/arc/transform/comma-wsp 语法、同元素文本与属性混合编辑、`comparison_json` 映射、命名空间 `<svg:text>`、空文本/零值与无效保护区 fail-closed 十类边界。未增加 `replace_with`、生图或任意外部素材能力。演示默认改写系统临时目录，避免运行时 PNG 污染文本提交包。

### 数值方法复现

1.2.0 支持单个 `{metric,value}` 参考对象；candidate 只覆盖同名指标并保留其他全局参考；新增 `percent/percentage/%` 容差及 `rel/abs` 别名。零参考值的 `rel_error=null`、`relative_error_defined=false`，仅精确观测可通过相对/百分比判定，不再以 `1e-12` 构造误差。`comparison.csv`、`results.csv` 增加 `within_tolerance`，独立校验器采用同一数学语义。

### 防御性语言编辑

1.2.0 将混合“研究发现+空泛退让”句改为显式子句边界编辑，保留真实发现和不确定性；中文双重 hedge、caution、future-work 与英文规则归入同一决策。证据按单条 material 匹配，禁止跨记录拼凑支持；重复限制要求双向词汇覆盖，避免删除新增人群、比较或约束。支持多 excerpt/段落/section 范围及叙述性结构锁，Agent 可清理授权段落邻接空白但不能改相邻命题。`counts.blocked` 由独立校验器按理由行重算。

### 实验方案生成与优化

1.2.0 强化样本量输入域和比例/标准化效应计算，拒绝非有限值、嵌入单位、布尔值、残缺方法对和竞争方法；保留 `mM`/`mm`、`µM`/`µm` 的量纲差异。`per_sample` 步骤按候选 `total_n` 计算工作量，显式转换 `s/min/h/d`，关键路径按执行顺序输出；未知样本量、环、负时长或单位不兼容时不生成排期。成本区分已知 subtotal 与完整总成本，混合币种、缺失数量/价格和不可用资源不判为可负担。预检拆分假设可检验性、随机化/区组/盲法、判定门、风险替代路径、伦理、资源与非预算约束；测量须显式 `qc_pass=true`，修订须连接测量证据并处置显式 review request。未运行 BayBE 优化、真实实验或真实 Opentrons 协议模拟。

### 检索覆盖率与遗漏分析

1.2.1 恢复历史最佳的 matchable 主 `missed/baseline_missed` 口径，同时以 `eligible_missed/baseline_eligible_missed` 和 `miss_analysis` 保留所有 unmatchable eligible 遗漏。普通 API `message=Success/No results` 不再误报失败；精确 DOI/PMID/arXiv 命中遇弱元数据冲突时保留命中并标记 `needs_review/metadata_conflicts`，标题匹配仍执行硬冲突过滤。基线来源状态与补检失败按 phase 隔离。`below_threshold` 恢复历史最佳的全日志增益判定，新增“小首轮、大后续轮”回归；零/低增益只满足停止条件，`saturated=null`，不声称有限日志证明穷尽。输出 contract 支持 JSON Schema 字段/required 语义及独立哈希复核。

## 本地验证证据

全部测试于提交前实际运行，合成 fixture 仅证明工程行为，不是官方案例答案或真实实验结果。

| 挑战 | 实际验证结果 |
|---|---|
| G03 | `SELF-TEST PASS`；`ADVERSARIAL TEST PASS (94 checks)`；两轮 demo `status=ok`，独立校验 0 errors/0 warnings；变化像素 25,924，bbox `[332,277,860,636]`；v0/r1/r2 哈希前缀保持 `08266233575b`/`8a860e7e7588`/`802567272a5b` |
| 数值复现 | `SELF-TEST PASS`；mini A pass/B fail，`partially_reproduced`；独立校验 `ok=true`、0 errors/0 warnings |
| 防御编辑 | `SELF-TEST PASS`；正向 94/94、负向 184/184，共 278 项；demo 7 spans、必要限制 1/1 保留，独立校验 0 errors/0 warnings |
| 实验方案 | 65 项端到端检查通过；49 项决赛边界回归通过；prepare/finalize 与独立校验通过；standalone mini `ok=true`、0 errors/0 warnings，126 样本对应 17.12 working days |
| 覆盖率 | `SELF-TEST PASS`；demo 基线 `3/7=0.4286`、最终 `7/7=1.0`，四条基线遗漏保留归因，独立校验 0 errors/0 warnings |

五包预检均为 UTF-8 文本资源，文件数依次 16、16、18、16、15，大小均低于 300 KB；无二进制、symlink、`.pyc` 或 `__pycache__`，每文件低于 500 KB，每包低于 2 MB，所需 `name`/`description` frontmatter 存在。`git diff --check` 无错误。机器可读结果见 [finalist_preflight.json](evidence/finalist_preflight.json)。

## 提交回执与配额

提交脚本包含显式配额保护，只调用三个合格挑战；`challenge-44dab433` 与 `challenge-0467f5db` 未调用提交。回执见 [finalist_submission_receipts.json](evidence/finalist_submission_receipts.json)，最新状态见 [finalist_attempt_status.json](evidence/finalist_attempt_status.json)，三条实际自测 trace 位于 `bohr/evidence/traces_finalist5/`。

| 挑战 | 新 attempt | 当前评分状态 | 提交后本轮配额占用 |
|---|---:|---|---:|
| G03 | `161966` | queued，`scoreIsFinal=false` | 5/5 |
| 数值复现 | `161967` | queued，`scoreIsFinal=false` | 4/5 |
| 实验方案 | `161969` | queued，`scoreIsFinal=false` | 4/5 |
| 防御编辑 | 无 | 未提交；历史五次已满 | 5/5 |
| 覆盖率 | 无 | 未提交；历史五次已满 | 5/5 |

只有 `scoreIsFinal=true` 的结果才可写为最终分。当前不将 queued 状态写成提高、保持或下降；各题历史最佳继续按首表保留。

## 证据边界

公开排行榜不暴露固定案例逐例答案和完整私有评分日志，因此本轮优化依据是可复现缺陷、历史代码差异和任务合同，而不是对隐藏评分的因果断言。本地对抗测试不能替代平台正式案例；平台自动评分也不等于人工获奖评审。所有包保持无账号、令牌、API Key、预置官方答案或新增强制第三方运行时依赖。
