# SUBMISSION — 选题新颖性：把“首创”限定在给定先验工作内

作品：`scoped-topic-novelty-assessment`（challenge-041f89c5，Bohr Product 2026-12，Deep research 赛道）。

## 好任务

新颖性评估最容易被写成“我们首次提出 X”，却不说明与哪篇工作比、比的是什么、差别在哪。
常见失败包括：只给一句“与现有研究不同”，不列 shared terms；把方法组合说成全新；把没有
实验支撑的性能数字当成创新点；或者反过来，因为语料里没搜到就直接宣称全球首创。

这个任务值得做，因为选题评估要能支撑决策：哪些 claim 已被覆盖、哪些只是增量、哪些因为
证据不足无法判断、还缺什么才能成立。Skill 把 proposal 拆成 claim，逐条与给定 prior work
做可复算的 coverage/Jaccard 比较，给出 claim 级与项目级 verdict，并显式标注
`global_novelty_claim: false`；缺证据的地方写进 missing，而不是用更肯定的措辞补上。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 解析 proposal 的 title/abstract/claims/methods/data/context/evidence；
   - 无显式 claim 时抽取 “we propose / we develop / we show” 句，最多 8 条；
   - 对每条 claim × 每篇 prior 计算 coverage（claim 被覆盖比例）与 Jaccard，
     识别 method family，给出 identical/overlapping/related/distinct；
   - 按 claim 类型（method/validation/performance/application）判定
     novel/incremental/not_novel/unclear；performance 且无证据 → unclear；
   - 输出 closest prior、shared terms、差异、confidence 与 basis；
   - 项目级 verdict + confidence 限定在 `supplied prior-work corpus (N works)`。
2. 阅读 `novelty.md`、`claims.csv`、`comparisons.csv`；确认每条 claim 的最近 prior 与
   差异，确认 `missing_evidence` 里列出了缺实验/缺评估计划的项目。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立重算 coverage 关系，检查
   closest prior 是否为最大 coverage、verdict 与 relation 是否一致、是否出现全球新颖性断言。

### 关键设计

- **作用域固定**：`scope = supplied prior-work corpus (N works)`；
  `global_novelty_claim=false`、`live_search=false` 是结果字段和校验不变量。
  “novel” 只表示“在该语料中未找到接近的 prior”。
- **claim 先行**：每条 claim 有 id/type/support_status；不再用整段摘要做一次模糊比较。
- **双指标**：coverage 回答“claim 有多少被这篇 prior 覆盖”，Jaccard 惩罚长而泛的 prior；
  两者同时报告，避免单一分数误导。
- **relation 阈值透明**：identical 需 coverage≥0.80 且 Jaccard≥0.45 且同 method family；
  overlapping ≥0.55/0.35；related ≥0.30/0.15；否则 distinct。validator 按同一公式重算。
- **verdict 保守**：identical → not_novel；overlapping → incremental；related/distinct 且
  claim≥5 个实词 → novel；claim<4 词或无 prior → unclear。数字型 performance claim
  没有 proposal evidence/evaluation plan → 一律 unclear，不把“声称提升 25%”当成创新证据。
- **差异可见**：每条比较列出 claim 有而 prior 无的 method 元素、prior 有而 claim 无的元素，
  以及 coverage 偏低提示；这些是线索，不冒充语义蕴含。
- **缺失证据单列**：`verdict.json.missing_evidence` 与报告同时列出缺证据的 claim、缺
  methods/data/evaluation plan、以及只有标题的 prior。

### 适用条件

适用于“给定 proposal + 有限 prior-work 列表 + 需要 claim 级新颖性/增量判断与差异说明”的
选题评估、related-work positioning、贡献审计。不适用于实时 prior-art/专利检索、法律意义上
的新颖性、科学质量/可行性/伦理评审或基金推荐。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 输入 | 1 份 proposal、3 条 claim、7 篇 prior work |
| 比较 | 21 条 claim × prior，全部 prior 覆盖 |
| C1（hybrid 方法） | 最近 W3，coverage 69%，overlapping → incremental（0.65） |
| C2（12 个长期试验验证） | 最近 W4，coverage 63%，overlapping → incremental（0.55） |
| C3（误差降低 25%） | 最近 W1，coverage 63%，但无 proposal evidence → unclear（0.35） |
| 项目 verdict | incremental，confidence 0.55，scope 为 7 works |
| 缺失证据 | 2 条：C3 无证据、无 evaluation plan |
| 全局断言 | `global_novelty_claim=false`、`live_search=false` |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | claim verdict/closest prior 完全一致 |
| 空 proposal | `status: empty` |
| 无 prior | 全部 unclear、`status: partial`，不误报 novel |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `reviewer_notes` 保留并列入 `unmapped` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 常把“方法组合”直接写成“首次提出”，或用一段定性描述替代逐条比较；本 Skill
要求每条 claim 绑定 closest prior、coverage、shared terms 和差异。基础 Agent 也容易把
未做实验的性能数字当作创新点；本 Skill 将 `asserted_without_evidence` 的 performance claim
强制标为 unclear 并列入 missing。以上差异在合成例上可复现，正式案例上的幅度未知，需平台
白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，仅标准库）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/expected.md`（合成）
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/research/challenge-041f89c5
