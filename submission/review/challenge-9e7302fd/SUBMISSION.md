# SUBMISSION — 方法与统计审查：把“方法有问题”落成可定位的条目

作品：`methods-statistics-review`（challenge-9e7302fd，Bohr Product 2026-12，Academic review 赛道）。

## 60 秒演示

```bash
python scripts/demo.py
```

一条命令跑通审查与独立校验：合成手稿输出 7 个定位问题（2 high / 4 medium / 1 low），其中 `n=2` 仍做检验、`p=0.000` 为 high；validation 0 errors / 0 warnings。完整路演脚本见 `ROADSHOW.md`。

## 好任务

方法与统计审查最常见的问题是“泛泛而谈”：说样本量不足却不写 n 是多少，说统计方法不当却
不指出用了什么检验，说“未控制多重比较”却没有列出比较数量，或者把“未报告盲法”直接写成
“存在偏倚”。作者无法据此修改，编辑也无法判断严重程度。

这个任务值得做，因为方法审查的产出应当是**可执行的修改清单**：每条问题有 domain、severity、
原文 locator 与 quote、具体发现、可操作建议；未报告与不适用要分开；统计句子要能盘点出
test、p 值、effect size、CI 和 assumption 检查。Skill 用规则化清单覆盖设计、样本量、随机化、
盲法、缺失数据、统计检验、多重比较、效应量与报告有效性，并明确它只审“报告”，不做重分析、
不重算 p 值、不把未报告等同于不端。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 解析 manuscript 的 text/sections/path，切段切句并生成 locator；
   - 识别 design、n、randomization、blinding、missing data；
   - 盘点每个统计句子的 test、p 值、effect size、95% CI、assumption cue；
   - 触发规则：无 design / 无 n / n<3 / 非随机 / 未报告盲法或缺失处理 / p 无检验 /
     检验无假设检查 / p=0.000 / 显著性无效应量 / 效应量无 CI / 多 outcome 无校正 /
     观察性设计无混杂调整 / meta 分析无异质性；
   - 每条 issue 给 severity、locator、quote、finding、recommendation、confidence；
   - 输出 9 域 checklist（pass/concern/not_reported/not_applicable）与 overall severity。
2. 阅读 `methods_report.md` 与 `issues.csv`；逐条核对 quote 与 locator；对“not_reported”
   条目确认不是误判为“不适用”。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立重读 manuscript，验证 locator
   可解析、quote 逐字、severity 计数与 overall 可重算、每个 concern 有对应 issue、报告中
   的 p 值/检验名确实出现在原文。

### 关键设计

- **报告审而非重分析**：不读取原始数据、不重算 p 值、不做功效计算；结论措辞是
  “not reported”“impossible p-value”，不是“数据造假”。
- **严重度有规则**：n<3、p≤0 或 p>1、非随机分配 → high；无 n、无盲法声明、无缺失处理、
  显著性无效应量、多 outcome 无校正、观察性无混杂调整 → medium；无假设检查、效应量无 CI →
  low。overall 取最高级别。
- **locator 与 quote 必备**：有原文依据的 issue 必须给出真实句子位置；“未报告”类 issue
  明确无 locator/quote，并允许 medium，但 high 必须有 locator，防止把猜测标成事实。
- **九域 checklist**：design、sample_size、randomization、blinding、missing_data、
  statistics、multiplicity、effect_size、reporting；`concern` 必须能对应到同域 issue，
  validator 强制检查。
- **统计盘点独立**：`stats_inventory.csv` 逐句记录 tests、p_values、effect_size、CI、
  90/95/99 等显式 `ci_levels`、assumption_checked；validator 要求 p 值与检验名出现在该句
  quote 中，独立复核 CI 水平，且 p 值在 manuscript 中出现，杜绝编造统计量。
- **跨结局不借用**：Outcome A 的完整结果不会替 Outcome B 补 effect size、CI 或结果层面的
  假设检查；显式 outcome 标签形成局部上下文，通用 Methods 假设声明才可用于全研究。
- **保守一致性复核**：同一可加效应估计的 95%CI 排除 0、精确 p>0.05 时给 medium 人工复核，
  核对模型/调整/双侧检验，不重算 p、不直接断言硬错误；90%/99%CI 同样进入盘点。
- **补充报告 facet**：记录样本量依据与变量定义是否出现及原文位置；facet 缺失本身不新增
  issue，避免让信息完整的 clean RCT 因可选覆盖项而失败。
- **p=0.000 单列**：作为不可能概率给 high，并建议报告 p<0.001，而不是笼统“统计报告不规范”。
- **不适用与未报告分开**：观察性研究的盲法标 `not_applicable`，干预实验未写盲法标
  `not_reported`；避免把所有缺失都算成同一类问题。

### 适用条件

适用于“给定 manuscript（或 methods/results 段）+ 需要方法学/统计报告审查、问题清单、
严重度分级、修改建议”的审稿与编辑核查。不适用于原始数据重分析、功效计算、统计代码复现、
学术不端调查或完整 CONSORT/STROBE/ROBINS-I 评价。

## 好效果

平台公开显示分为 **85.0**（2026-12-13 快照；作者排名 5/49，单次排名 5/170）。这是平台对本次提交的自动评分，不是三个固定案例的逐例人工对照，也不等同于相对基础 Agent 的白板增益；平台仍会用自己的固定案例复核。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS`；另覆盖 clean RCT、同段多句 locator、背景设计隔离、animals/fields、技术重复、p 值操作符、多重比较否定、multiple imputation、跨结局局部 effect/CI/假设、90/99%CI、95%CI/p 保守一致性、样本量依据/变量定义 facet、缺失 PDF 与 contract 别名 |
| 设计 | randomized_controlled_trial |
| 样本量 | [2, 24]，min=2 → M001 high，quote 指向 n=2 句 |
| 随机化 | “randomly assigned” → pass |
| 盲法 | 未报告 → M002 medium，checklist not_reported |
| 缺失数据 | 未报告 → M003 medium |
| 统计 | t-tests 无假设检查 → M004 low |
| p 值 | p=0.000 → M005 high（impossible p-value） |
| 效应量 | 只有 p=0.03、无效应量 → M006 medium |
| 多重比较 | five outcomes 无校正 → M007 medium |
| 总计 | 7 issues：2 high、4 medium、1 low；overall=high |
| Checklist | 9 域齐全；design/randomization pass；blinding/missing_data not_reported |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | issue id/domain/severity/locator 完全一致 |
| 空 manuscript | `status: empty` |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `reviewer_notes` 保留并列入 `unmapped` |

这些是工程可复现结果，不是平台对正式案例的逐例人工评审；平台公开显示分见上。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 常给“样本量偏小、统计方法不当、建议补充”这类无定位结论；本 Skill 每条 issue
绑定 domain、severity、quote 和 locator，并给出具体修改建议。基础 Agent 也容易把“未报告”
写成“存在偏倚”或把观察性研究误判为“缺盲法”；本 Skill 用 `not_reported`/`not_applicable`
区分，并把 p=0.000、n=2 等硬错误单列为 high。以上差异在合成例上可复现，正式案例上的幅度
未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，仅标准库）
- 一键演示：`scripts/demo.py`
- 路演脚本：`ROADSHOW.md`
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/fixtures/manuscript.md`、`examples/expected.md`（合成）
- 版本：1.2.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/review/challenge-9e7302fd
