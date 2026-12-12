# SUBMISSION — 有界实验优化（challenge-ec02b694）

作品：`bounded-experiment-optimizer` Skill（2026-12 月度赛，experimental-design 赛道）。

## 好任务

“帮我优化温度、pH 和催化剂”听起来像一道最优化题，实际首先是一道设计题：因素
必须有有限定义域，约束必须真的筛掉不可行点，下一批实验要有重复和对照，预算要
能算出 runs。基础 Agent 常直接给一个“最优组合”（往往是语言模型记忆里的常见值），
没有数据、没有模型、没有约束检查；或者给一个看似专业的 CCD，却不说明哪些点被
约束排除。

这个任务值得做，因为实验优化最贵的错误是**在没有响应数据时声称最优**。一个可复核
的设计必须同时满足：每个因素域有限；每个设计点过约束；三种设计用同一把尺子比较；
推荐有理由；有数据才拟合模型，有模型才报 optimum，并给出模型区间和“需实验验证”
的 caveat。Skill 把这些写进 `constraints_check.csv`、`response_model.json` 和
`optimization.md`。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 读取 factors/constraints/objectives/budget；枚举有限可行域；生成 screening
     factorial、face-centred CCD、LHS 三种设计；按信息分/预算推荐一个；写
     `design.json`、`design.csv`、`next_runs.csv`、`constraints_check.csv`、
     `candidates.csv`、`response_model.json`、`optimization.md`、`plans/V*.md`。
2. 读 `constraints_check.csv`：所有 `ok=True` 才能进入 next runs；冲突约束会返回
   `partial` 且无可行点。
3. 若有历史响应数据，放入 case 的 `data_files`；模型仅在 `p+2` 行以上时拟合，
   输出 R²、LOOCV、optimum 和 CI。没有数据时 `optimum` 为 null。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核有限域、约束解析/满足、runs/replicates、唯一推荐、成本算术、
     model-status/optimum 一致性和 contract。

### 关键设计

- **有限域枚举**：连续因素按 step 生成有限网格（默认 5 级）；分类因素只用给定
  levels；不做无限连续搜索。
- **安全约束求值**：受限 AST 只允许数字、因素名、`+ - * /`、比较、
  `and/or/not`、括号；拒绝属性/调用/下标/未知名字；解析失败会报告，不静默忽略。
- **三种设计**：
  - V1 screening：≤4 连续因素做全因子 `2^k`，否则半因子（最后一列奇偶校验）+
    中心点；分类因素取端点；
  - V2 RSM：face-centred CCD（`2^k` 角点 + `2k` 轴点 + 3 中心点）；
  - V3 LHS：拉丁超立方，每因素每层一点，固定 seed。
  所有点过同一组约束，被删点计数。
- **runs/replicates/cost**：`n_runs = n_unique × replicates`；run budget 截断要披露；
  `known_cost = n_runs × cost_per_run`，缺单价则为 unknown。
- **无数据不报最优**：`response_model.status=no_data`、
  `optimum_status=not_estimated_no_data`、`optimum=null`。
- **有数据才拟合**：二次响应面（截距 + 线性 + 两两交互 + 平方），
  `p+2` 行门槛，R²/LOOCV，optimum 只在可行网格上取，附模型 SE/95% CI，并声明
  “模型估计，不是实测，需验证”。
- **信息分是启发式**：明确不是 D-optimal/Bayesian，只用于同约束下排序。

### 适用条件

适用于有限因素域、可表达约束、run budget 的筛选/响应面/空间填充设计，以及有历史
响应数据时的二次模型拟合。不适用于未知函数的无约束全局优化、昂贵黑箱的贝叶斯
优化，或没有数据却要求“最优参数”。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成 case/data，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 可行网格 | >0，所有 `constraints_check` 为 True |
| 设计 | 3 个 versions，恰好 1 个 recommended |
| 无数据 | `response_model.status=no_data`、`optimum=null`、状态显式 |
| 有数据 | 二次模型 R² > 0.95，optimum 在 temperature≤60、pH≤7.5 内 |
| design.csv | 不含 predicted response（设计点不是预测值） |
| 冲突约束 | `partial`，无可行点、无 optimum |
| 独立校验 `validate.py` | `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实体系的响应面或最优条件。
