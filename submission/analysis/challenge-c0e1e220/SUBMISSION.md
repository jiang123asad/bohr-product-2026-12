# SUBMISSION — 设计驱动的统计分析（challenge-c0e1e220）

作品：`design-based-statistics` Skill（2026-12 月度赛，data-analysis 赛道）。

## 好任务

同一张表，换个检验就能换出一个“显著”结论。基础 Agent 常见的做法是：看到两组就
跑 t 检验，看到三组就跑 ANOVA，不检查正态性和方差齐性，不报告效应量，不说明
多重比较，把探索性比较写成确证性结论；遇到配对设计仍然按独立组处理。结果是
p 值有了，但设计、假设和结论强度对不上。

这个任务值得做，因为统计输出会直接进入论文、审稿和决策。一个可复核的分析必须
同时说清：比较的是什么、为什么选这个检验、假设是否成立、效应有多大、区间是
多少、做了多少次比较、哪一个是确证性的。Skill 把这些写进 `stats_plan.json` 和
`tests.csv`，而不是只给一行 p 值。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare`
   - 读取真实表，推断/接受设计、结局、分组、配对字段；做完整描述统计、假设检查、
     检验选择、效应量与 CI、多重比较，写出 `report.md`、`tests.csv`、
     `descriptives.csv`、`assumptions.csv`、`stats_plan.json`。
2. 阅读 `stats_plan.json` 与 `assumptions.csv`，确认设计、确证/探索模式、alpha 和
   多重比较族，把最终计划写入 `/app/work/stats_plan.json`。
3. `python scripts/run.py ... --stage finalize --work /app/work`
   - 合并 agent 计划并重跑，重写全部产物。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核设计、精确 p、效应量/CI 算术、多重比较、重复行和 contract。

### 关键设计

- **设计优先**：独立两组、独立多组、配对前后、重复测量、趋势、分类关联分别走
  不同的检验路径；配对数据不会被悄悄当成独立组。
- **假设检查有结论**：Shapiro-Wilk / D'Agostino、Levene、配对差值正态性、卡方
  期望频数；每项标 `pass/fail/unknown` 并记录采取的动作。
- **效应量与区间**：Hedges g、rank-biserial、eta²/omega²、Cramér's V、OR，均附
  95% CI（无法定义时说明原因）。
- **精确 p + 多重比较**：默认 Holm，探索性筛选可用 BH；族大小、方法和 adjusted p
  写入计划与结果；不把 `p<0.05` 当结果。
- **确证/探索分离**：只有计划预先指定的结局、对比和方向才算确证性；其余明确标
  `exploratory`，不升级为确证结论。
- **不挑检验**：不对同一对比试多种检验取最小 p；设计不明确时选保守路径并标
  `to_confirm`。
- **缺失不插补**：每个检验使用完整案例，报告实际 n 和缺失数；不做均值填充。

### 适用条件

适用于有明确结局/分组/配对结构、需要假设检验或关联分析的表。不适用于因果识别、
预测建模、复杂混合效应模型（除非设计已明确）或数据清洗。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成独立数据 | 16 行，删除 1 行完全重复，15 行进入分析 |
| 设计/模式 | 独立两组，`exploratory`；p 值有 Holm 校正 |
| 效应量 | 报告 Hedges g 与 95% CI |
| 配对数据 | 10 对，按配对路径分析 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 无分组/单组 | 只出描述统计，不强行检验，返回 `partial` 并说明 |

这些数字只说明工程路径可跑通，不代表任何真实实验的统计结论。
