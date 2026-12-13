# 路演说明：研究方法与统计审查

## 一句话

把“统计部分看起来有问题”变成一份**逐条定位、可修改的审稿清单**：每个问题有 section/paragraph/sentence 定位、原文引用、严重程度、为什么是问题和具体修改建议。

## 30 秒演示

```bash
python scripts/demo.py
```

合成手稿会输出：

- 设计识别：`randomized_controlled_trial`；
- 7 个问题：**2 high / 4 medium / 1 low**，总体 `high`；
- 两条 high：`n=2` 仍做显著性检验、报告 `p=0.000`；
- 每条带 locator，例如 `manuscript#p1/§Results/¶3/s1`；
- `validation.json`: `ok=true`，0 errors，0 warnings。

## 3 分钟脚本

**0:00–0:30｜问题**

“作者和编辑最怕的不是‘统计有问题’这四个字，而是不知道问题在哪一句、为什么要改。常见输出是‘样本量偏小、建议补充统计方法’，作者无法据此修改，编辑也无法判断严重程度。”

**0:30–1:30｜运行**

```bash
python scripts/demo.py
```

指着屏幕：

- `Design=randomized_controlled_trial; 7 issue(s): 2 high, 4 medium, 1 low`；
- `M001`：`n=2` 仍做显著性检验；
- `M005`：`p=0.000` 是不可能值；
- 两条都有 `locator` 和原文引用。

说明这不是“审稿意见生成器”，而是九域检查：设计、样本量、随机化、盲法、缺失数据、统计方法、多重比较、效应量、报告规范。

**1:30–2:30｜可复核**

打开 `methods_report.md` 和 `issues.csv`：

- 每条 issue 有 domain、severity、locator、quote、finding、recommendation、confidence；
- `checklist.csv` 给出九域 pass/concern/not_reported；
- `stats_inventory.csv` 列出检验、p 值、效应量、置信区间；
- `validate.py` 独立检查 issue 定位、严重度计数和 contract。

现场可以指出：`p=0.000` 不是“很小”，而是不可能值；`n=2` 的显著性检验没有推断意义。这类问题规则明确、可复现，适合产品化。

**2:30–3:00｜边界**

“它只做报告层面的审查，不拿原始数据重算，不做 power calculation、p 值复算或学术不端判断；它是 cue-based，不替代 CONSORT/STROBE/ROBINS-I 正式 appraisal。没有看到的内容标 `not_reported`，不猜。”

## 评审可能追问

**这和直接让大模型审稿有什么区别？**

大模型能给泛泛意见，但很难保证每条都有精确定位、严重度和可复现规则。这里把九域检查、p 值合法性、样本量、多重比较、效应量等做成确定性规则，输出可被编辑逐条处理。

**会不会误报？**

规则优先，低置信度会标出来；没有报告的内容标 `not_reported` 而不是“有问题”。合成例中 7 条 issue 都有原文引用和 locator，便于人工复核。

**结果可信吗？**

合成样例只证明流程可复现；当前平台公开评分 **85.0**，作者排名 **5/49**，单次排名 **5/170**（2026-12-13 快照）。正式结论以平台评分为准。

## 为什么适合获奖

- **具体问题**：统计审查是论文投稿、编辑初审、同行评审的高频环节，输出直接可改。
- **可演示**：一条命令给出 7 条定位问题，两条 high 一眼能讲清。
- **可追责**：每条有 locator、quote、severity、recommendation；不是“建议补充统计”。
- **可集成**：可作为期刊/预印本平台的 pre-review 或作者自检工具；输入 manuscript，输出 issue list。

## 边界与证据

- 合成样例：`examples/mini_case.json` + `examples/fixtures/manuscript.md`，明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。
- 本地自测：`python scripts/selftest.py` → `SELF-TEST PASS`。
- 公开评分：85.0，作者排名 5/49，单次排名 5/170（截至 2026-12-13）。
- 不声称替代同行评审或统计咨询；不处理原始数据。
