# SUBMISSION — 文献筛选与智能排序

作品：`literature-screening-ranking` Skill（challenge-2dd1f64c，2026-12 月度赛）。

## 60 秒演示

```bash
python scripts/demo.py
```

一条命令跑通准备、判断合并、排序和独立校验；合成 5 条记录输出 4 个唯一研究、`keep=1 / maybe=1 / exclude=3`，并打印前三条排序和 `validation.json` 的 0 errors / 0 warnings。完整路演脚本见 `ROADSHOW.md`。

## 好任务

科研检索真正耗时的不是“找到”，而是“判断哪几篇值得先看”。候选集里经常混着：
标题含关键词但研究对象不对的论文、综述与原始研究、预印本与正式版本、同一研究的
多篇报道、摘要缺失的记录。基础 Agent 往往按词面重合排序，把真正相关的关键文献
压到几十位之后，而且给不出可复核的排除理由。

这个任务值得做，因为筛选结果直接决定后续读什么、引用什么。一个可复核的排序必须
同时满足三件事：相关性判断与明示的纳排标准一致；关键文献进入用户会先看的窗口；
每一条保留、待定、排除都能被另一个人按证据复现。Skill 把这三点固化成流程，而不
是给出一份“看起来合理”的列表。

## 好作品

### 怎么用

1. `python scripts/screen.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare`
   - 读取真实 `case.json`，适配字段与容器结构，完成归一化、版本归并、启发式预筛，
     写出完整 baseline `result.json`、`worklist.md`、`judgment_template.json`。
2. Agent 阅读 `worklist.md`，逐条核对研究对象、人群/物种、方法、结局和时间范围，
   把判断写入 `/app/work/judgments.json`（模板已给出字段与预填值）。
3. `python scripts/screen.py ... --judgments /app/work/judgments.json --stage finalize`
   - 合并 agent 判断，做版本组内判断转移、重复行降级、分层排序，重写
     `result.json`、`review.csv`、`review.md`。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json`
   - 独立复核覆盖、排名置换、标签词表、证据原文、DOI 来源、contract 保留、计数与平局披露。

### 关键设计

- **三层标签 + 五维判据**：`keep/maybe/exclude`，`direct/indirect/irrelevant`，
  对象、人群、方法、结局、时间五个 facet。`keep` 只给直接证据；综述默认
  `maybe/background`；摘要缺失默认 `maybe/insufficient_info`。
- **版本归并**：DOI/arXiv/PMID 精确匹配，加上标题-作者-年份的保守模糊匹配；
  正式版本为 canonical，预印本与重复导出保留原 id 并标 `duplicate_of`，不删除行。
- **标签优先排序**：先按 `keep > maybe > exclude` 分组，再按可解释分数排序；
  分数由相关性 0.50、设计 0.15、方法 0.15、时效 0.08、证据 0.07、元数据 0.05
  组成。平局按年份、规范化标题、id 确定性打破，并披露 `tie_group`。
- **冲突处理**：输入标注分歧升级为 `maybe/conflict`；同一研究多篇报道只在标识符
  或近同标题/作者/年份时归并；缺失年份不单独作为排除理由。
- **可追溯输出**：每条记录带 `reason_codes`、逐字证据、置信度、`judged_by`；
  `result.json` 保留原 `output_contract`，并把可识别字段同时写为顶层键；
  未识别字段置 `null` 并列入 `contract_compliance.unmapped`。
- **失败诚实**：候选集为空写 `status: empty`；输入缺失写 `status: error`；
  未获得 agent 判断时用启发式兜底并标 `status: partial`、`judged_by: heuristic`；
  不补造文献、DOI、年份或分数。

### 适用条件

适用于“给定研究问题/纳排标准 + 有限候选文献（至少标题，通常有摘要）”的筛选、
排序、去重和人工复核辅助。不适用于实时数据库检索、全文纳排、系统综述写作或
meta 分析。

## 好效果

平台公开显示分为 **70.0**（2026-12-13 快照；作者排名 11/52，单次排名 15/189）。这是平台对本次提交的自动评分，不是三个固定案例的逐例人工对照，也不等同于相对基础 Agent 的白板增益；平台仍会用自己的固定案例复核。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 新增边界回归 `scripts/regression_test.py` | 8 项通过：未审模板不冒充 agent、跨 case/损坏 JSON 回退、显式排除与置信度门槛、综述请求评分、稳定平局、缺标题、版本冲突、donor 证据 |
| 合成 5 条记录覆盖 | 5/5 逐条判断，无遗漏 |
| 预印本/正式版本归并 | `p2 -> p1`，`unique_works=4`，重复行保留并排最后 |
| 标签与排序 | `p1 keep` 第 1；`p3 maybe/background` 第 2；`p4/p5 exclude`；`p2 exclude/duplicate_version` 最后 |
| 独立校验 `validate.py` | `ok: true`，0 errors，0 warnings |
| 重复运行 | 两次排序完全一致（确定性 tie-break） |
| 无判断兜底 | 仍输出完整 `partial` 结果，5/5 覆盖，不崩溃 |
| 空候选集 | `status: empty`，空列表，不补造记录 |
| 缺失输入 | `status: error`，写明路径，不补造记录 |
| 中文字段/中文标题 | 能识别并排序；中文预印本标题可归并 |
| 嵌套 `queries` / dict-of-records | 均能抽取全部候选并保留 query id / map id |
| 标注冲突 | 升级 `maybe/conflict`，在 `conflicts` 中列出双方标签 |
| 缺失摘要/年份 | 标 `insufficient_info`/`unknown`，不单独排除，列入 `missing` |
| 输出 contract | 原样保留；`required_fields` 可填充；未知字段 `null` + `unmapped` |

这些是工程可复现结果，不是平台对正式案例的逐例人工评审；平台公开显示分见上，正式对照仍应由平台按题面生成。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 常见的“按标题词面排序”会把 `p5`（乳腺癌基因组学，标题含
hypertension）排到前面；本 Skill 的对象 facet 会把它判为 `exclude/out_of_scope`。
基础 Agent 也容易把预印本和正式版本算成两篇；本 Skill 归并为一个 work 并保留
两行 provenance。以上差异在合成例上可复现，但在正式案例上的幅度未知，需平台白板
对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/screen.py`（Python 3.10+，仅标准库）
- 一键演示：`scripts/demo.py`
- 路演脚本：`ROADSHOW.md`
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/*.md`
- 示例：`examples/*`（合成，明确标注）
- 版本：1.1.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/search/challenge-2dd1f64c
