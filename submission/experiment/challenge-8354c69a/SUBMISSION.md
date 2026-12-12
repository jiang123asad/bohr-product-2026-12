# SUBMISSION — 实验结果解读与异常分析（challenge-8354c69a）

作品：`experiment-interpretation-anomaly` Skill（2026-12 月度赛，experimental-design 赛道）。

## 好任务

拿到一组实验结果，人最容易犯的错不是算错，而是**把模式直接讲成机制**：处理组
更高就说“处理激活了通路”；一个点偏离就说“样本污染”；批次间差异被忽略；对照
缺失也照样比较；曲线已经饱和还继续解释斜率。基础 Agent 常给一段流畅的解释，
但观察、解释和后续实验混在一起，审稿人无法判断哪句是数据、哪句是猜测。

这个任务值得做，因为解读的价值不在于“讲得通”，而在于**知道什么时候不该讲**。
一个可复核的解读必须同时满足：观察有 n 和单位；异常有规则；批次/对照/饱和/数据
质量先于生物学解释被检查；每个解释标 `hypothesis_only` 并给出支持/反对证据；每个
后续实验能区分前两个假设。Skill 把这些写进 `observations.csv`、`hypotheses.csv`
和 `followups.csv`，而不是只写一段结论。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 自动识别表型（通用时间序列/剂量、弯曲 trace、计算实验）；做趋势（OLS、
     Mann-Kendall、change point）、robust z 异常、批次/对照/饱和/数据质量检查；
     生成 ranked hypotheses 和 discriminating follow-ups；写 `interpretation.md`
     及全部结构化产物。
2. 先读 `observations.csv`，再读 `data_quality.json`、`batch_effect.json`、
   `control_check.json`、`saturation.json`；在生物学解释之前排除 artifact。
3. 读 `hypotheses.csv`：每个假设有 rank、prior、evidence for/against、对应
   follow-up；所有假设都是 `hypothesis_only`。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核 observation/explanation 分离、排序、follow-up 链接、批次/对照/
     饱和披露、trace/计算实验一致性和 contract。

### 关键设计

- **观察 vs 解释**：`observations.csv` 只写测量模式、n、单位、来源；解释只出现在
  `hypotheses.csv`，且 `status=hypothesis_only`。
- **artifact 优先**：批次 n/均值/跨度与混杂检查、对照有无及响应、饱和平台、缺失/
  重复/单位歧义；这些先于生物学机制。
- **趋势有假设**：OLS slope + 95% CI + exact p、Mann-Kendall tau/p、change point、
  monotonicity；线性/独立/等方差假设显式记录。
- **异常有规则**：robust z `0.6745*(y-median)/MAD`，`|z|>3.5`；MAD=0 时用 IQR；
  每个异常给出规则和可能的 artifact，不直接归因。
- **假设排序**：artifact → design → biological；按 prior × 观察一致性 × 区分力排序；
  每条都有支持和反对证据。
- **后续实验能区分**：follow-up 写清 design、readout、decision rule、cost/time，
  以及它区分哪两个假设；不能区分的实验不列入。
- **trace 与计算实验分开**：弯曲 trace 提取 initial/final slope、max load、bending
  point、residual curvature；Iris 类数据做 5 split × 2 estimator 的计算实验，明确
  标 “Computational experiment”，不当湿实验结论。

### 适用条件

适用于单表实验数据的描述性解读、异常排查、批次/对照/饱和检查和后续实验设计。
不适用于因果识别、机制建模、或没有数据却要求解释。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 通用表 | 41 observations、≥2 trends、≥1 anomaly、≥5 hypotheses、≥1 follow-up |
| 对照 | `control_present=true` |
| 因果措辞 | 所有 hypotheses `hypothesis_only` |
| 五个 section | 全部存在 |
| 弯曲 trace | 8 traces，≥1 trace anomaly，bending features |
| 计算实验 | 5 splits × 2 estimators = 10 fold metrics，有 comparison |
| 空输入 | `status: empty` |
| 独立校验 `validate.py` | `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实实验的机制或异常归因。
