# SUBMISSION — 检索覆盖率与遗漏分析（challenge-0467f5db）

作品：`search-coverage-omission` Skill（Bohr Product 2026-12，search track）。

## 60 秒演示

```bash
python scripts/demo.py
```

一条命令跑通覆盖率计算、漏检归因和独立校验；合成样例输出 `3/7 -> 7/7`、4 条基线漏检（query/field/source 三类定位）和 0 errors / 0 warnings。完整路演脚本见 `ROADSHOW.md`。

## 好任务

"检索到很多结果"不等于"关键文献都找到了"。覆盖率分析最容易犯的四个错误是：
用检索结果自身反推分母，覆盖率自然接近满分；把没找到当成不相关；漏检原因泛泛写成
"数据库覆盖不足"；补充检索只是同义词重跑，命中集合没新增却报告遗漏下降。

这个任务值得做，因为覆盖率只有在**分母先冻结、分子可核对、漏检可归因**时才有意义。
研究者真正需要的是：这份综述/指南里的已知文献，哪些没找到；没找到是因为查询词、字段、
来源还是时间窗；补检之后到底新增了哪几篇，剩余遗漏还能不能解释。这个 Skill 把这四个
问题固化成一条可复算的链路。

## 好作品

### 怎么用

```bash
# Installed path: /skills/weekly-skill
python "/skills/weekly-skill/scripts/run.py" --input /input/case.json --task /input/task.md --out /app/output
python "/skills/weekly-skill/scripts/validate.py" --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
```

一次运行写出 `result.json`、`coverage_matrix.csv`、`misses.md`。`validate.py`
独立重读参考集，检查分母是否来自冻结参考集、逐条命中是否指向真实检索记录、每个基线
漏检是否有类别与证据、补检增益是否使用同一分母、contract 与哈希是否完整。

### 关键流程

1. **冻结参考集**：读取 `reference_set`/`references`/`gold_set`/`known_references`
   等容器，先对原始列表做 SHA-256（`reference_set.sha256`），再按 DOI/PMID/arXiv
   精确去重，其次按标题+第一作者+年份近似去重。原始条数、唯一条数、重复组都保留。
2. **资格分层**：撤稿/显式排除的条目标 `ineligible`；无标题且无标识符的条目标
   `unmatchable`。主分母 `matchable`、保守分母 `eligible`、总分母 `total` 同时报告，
   不隐藏任何一条。
3. **匹配阶梯**：DOI/PMID/arXiv 精确命中优先；弱元数据冲突保留命中并标
   `needs_review`/`metadata_conflicts`。标题匹配仍先排除标识符、作者和年份硬冲突，
   再按标题+作者+年份精确 → 标题相似度 ≥0.92 模糊 → 标题 ≥0.96 但作者/年份缺失的
   `needs_review`。每个命中记录方法、置信度、匹配到的记录 id、来源与查询 id。
4. **基线漏检归因**：在补检之前先对主检索的漏检做归因，类别包括
   `time_window_gap`、`source_unavailable`、`source_gap`、`field_restriction`、
   `query_term_gap`、`title_variant`、`identifier_gap`、`not_retrieved_unknown`。
   每条带 query/field/source/window、缺失词、证据与可执行修复建议。
5. **补检边际收益**：按输入顺序评估补充查询，每条查询只计入"首次由它命中"的参考；
   `coverage_before`/`after` 使用同一固定分母；逐查询、逐轮、停止规则
   （`no_new_hits`/`below_threshold`/`end_of_log`）全部输出。`below_threshold`
   延续历史最佳的全日志增益口径，不因单个早期低增益轮次误停。补检没有新增就报 0，
   不把"又跑了一次"当成改进。
6. **保留基线结论**：补检填上的漏检仍保留在 `miss_analysis` 中，标
   `resolved_by_supplemental=true`，不会被"最终覆盖率 100%"擦掉。
7. **双口径兼容**：主 `missed`/`baseline_missed` 保持 matchable 历史口径；
   `eligible_missed`/`baseline_eligible_missed` 和 `miss_analysis` 额外覆盖 unmatchable
   eligible 条目，既不漏报，也不悄然改变旧下游字段的含义。
8. **停止不等于饱和**：零新增/低增益只满足停止规则，`saturated=null` 并说明
   无法由有限日志证明穷尽；基线来源状态与补检阶段失败严格隔离。

### 适用条件

适用于"已有综述/指南参考集 + 一份检索日志（可含补检）"的覆盖率审计。不适用于实时检索、
全文纳排、系统综述正式筛选，或在没有参考集时估计全局查全率。

## 好效果

平台公开最佳为 **80.0**（attempt `157156`，2026-12-14 快照；作者排名 4/47，单次排名 5/157）。后续四次分别为 78、77.6667、78.3333、77.6667，未覆盖历史最佳。1.2.1 是配额用尽后的兼容性与正确性增强，未进行平台复评；以上是自动评分，不是逐例人工对照或基础 Agent 白板增益。

已实际完成的本地合成自测（`scripts/selftest.py`，明确标注
`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 | `SELF-TEST PASS`；另覆盖 Crossref/EuropePMC 原始响应、unparsed/failed 状态、跨 query ID、匹配硬冲突、撤稿重复组、at-stop/full-log、空分母与 validator 反假通过 |
| 决赛兼容回归 | matchable/eligible 双清单、精确 ID 的元数据冲突复核、普通 API message、阶段隔离、JSON Schema required、非饱和语义均通过 |
| 参考集去重 | 9 条原始 → 8 条唯一（`r1dup` 并入 `r1`） |
| 资格分母 | 1 条撤稿 → `ineligible`；7 条 `eligible`/`matchable` |
| 基线覆盖 | 3/7 = 42.86% |
| 漏检分类 | 4 条基线漏检分别归为 `query_term_gap`、`time_window_gap`、`source_gap`、`field_restriction` |
| 归因定位 | 分别定位到 q3/title、q4/2015–2026 排除 2010、embase 未检索、q3 title-only |
| 补检 | 5 条查询、3 轮，逐轮新增 [3,1,0] |
| 补检增益 | 最终 7/7 = 100%，绝对增益 +57.14%，相对增益 100% |
| 固定分母 | 补检前后 `denominator_matchable=7`；删除检索日志后分母仍为 7、分子 0、覆盖率 0.0 |
| 停止规则 | 第 3 轮 0 新增 → `no_new_hits` |
| 无补检 | `performed=false`，`marginal_gain=null`，不声称提升 |
| 独立校验 | `validate.py` → `ok: true`，0 errors，0 warnings |
| 重复运行 | 参考状态、匹配方法、漏检类别完全一致 |
| 空参考集 | `status: empty` |
| 缺失输入 | `status: error`，写明路径 |
| 中文/UTF-8 | 标题与 JSON 输出均为 UTF-8 |

这些是工程可复现结果，不是平台对正式案例的逐例人工评审。平台公开显示分见上；正式对照仍应由平台白板生成。

## 文件与复现

- `SKILL.md`：用途、输入输出、工作流、判定规则、失败处理、限制
- `scripts/run.py`：覆盖率引擎（Python 3.10+，仅标准库）
- `scripts/demo.py`：一键合成演示
- `ROADSHOW.md`：3 分钟路演脚本、评审追问与边界
- `scripts/validate.py`：独立结构校验（重点检查分母来源）
- `scripts/selftest.py`：合成端到端测试
- `references/method.md`、`output-contract.md`、`failure-modes.md`
- `examples/mini_case.json`、`expected.md`（合成，明确标注）

版本 1.2.1。不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/search/challenge-0467f5db
