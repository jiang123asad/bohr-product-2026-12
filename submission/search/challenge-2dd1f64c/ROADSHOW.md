# 路演说明：文献筛选与智能排序

## 一句话

把 200 条候选文献变成一份**可复核的 top-k 清单**：每条都有 `keep/maybe/exclude`、相关性、逐字证据、排除理由和版本归并记录，而不是一段无法追责的“相关性排序”。

## 30 秒演示

```bash
python scripts/demo.py
```

无需 API key、网络或第三方包。合成样例 5 条记录会输出：

- 4 个唯一研究（1 组预印本/正式版本被归并，两行 provenance 都保留）；
- `keep=1, maybe=1, exclude=3`；
- 第 1 条是目标 RCT，第 2 条是综述（`maybe/background`），第 3 条是大鼠实验（`exclude/irrelevant`）；
- `validation.json`: `ok=true`，0 errors，0 warnings。

这就是产品团队在路演现场能看到的“输入 → 判断 → 证据 → 复核”闭环。

## 3 分钟脚本

**0:00–0:30｜问题**

“检索工具已经能返回几百篇，但研究者真正花时间的是判断哪几篇值得先读。关键词命中不等于研究对象对：大鼠实验、综述、预印本、同一研究的重复报道都会混进来。基础 Agent 往往按词面重合排序，给不出可复核的排除理由。”

**0:30–1:30｜运行**

```bash
python scripts/demo.py
```

指着屏幕上的三行：

1. `keep/direct` 的 RCT，score 100；
2. `maybe/background` 的 systematic review，score 65.95；
3. `exclude/irrelevant` 的大鼠实验，score 41.45。

说明排序不是“模型感觉”，而是先按 `keep > maybe > exclude` 分层，再按相关性、设计、方法、时效、证据、元数据六项加权；平分时按年份、标题、id 确定性打破，并公开 `tie_group`。

**1:30–2:30｜可复核**

打开 `review.md` 或 `review.csv`：

- 每条保留/待定/排除都有 `reason_codes` 和逐字 `evidence`；
- 预印本与正式版本归入同一 `version_group`，正式版为 canonical，重复行保留 `duplicate_of`；
- `result.json` 保留原始 `output_contract`，未知字段写 `null` 并列入 `unmapped`；
- `validate.py` 独立重读输入与结果，检查覆盖、排序置换、证据原文、DOI 来源和计数。

现场可以改一条判断，重新跑 `finalize`，说明“人改的是语义判断，排序和审计仍由确定性引擎执行”。

**2:30–3:00｜边界**

“它只做有限候选集的标题/摘要筛选，不做实时数据库检索、全文纳排或综述写作。输入缺摘要时会标 `insufficient_info`，不会补造文献；没有 agent 判断时输出 `partial` 和 `judged_by=heuristic`，不会假装完成。”

## 评审可能追问

**这和直接让大模型排序有什么区别？**

大模型可以给相关性判断，但很难保证同一输入两次排序一致、每条都有逐字证据、版本归并和 contract 保留。这个 Skill 把“判断”和“可复核的排序/审计”分开：Agent 负责语义，脚本负责确定性排序、证据校验和失败披露。

**换一个数据格式还能用吗？**

`screen.py` 适配 `candidates/papers/records/items/results`、嵌套 `queries`、dict-of-records，以及 `title/paper_title`、`abstract/summary`、`year/publication_year` 等常见别名；未知字段不猜，列入 `missing`/`unmapped`。

**结果可信吗？**

合成样例只证明流程可复现，不冒充正式案例答案。当前平台公开评分 **70.0**，作者排名 **11/52**（2026-12-13 快照）；正式结论以平台评分为准。

## 为什么适合获奖

- **具体问题**：不是“帮我读论文”，而是“在有限候选集里做可复核的纳排与排序”，直接决定后续读什么、引用什么。
- **可演示**：一条命令、5 条记录、3 行排序、1 份 validation，3 分钟内能看完。
- **可追责**：每条判断有证据和 reason code；失败会标 `partial/empty/error`，不补造。
- **可扩展**：换成真实 `case.json` 即可；Agent 判断与确定性引擎分离，方便接入产品流程。

## 边界与证据

- 合成样例：`examples/mini_case.json`，明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。
- 本地自测：`python scripts/selftest.py` → `SELF-TEST PASS`。
- 公开评分：70.0，作者排名 11/52，单次排名 15/189（截至 2026-12-13）。
- 不声称“超过基础 Agent 多少分”；没有平台白板对照就不报增益。
