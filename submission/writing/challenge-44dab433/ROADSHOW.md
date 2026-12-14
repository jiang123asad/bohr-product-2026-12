# 路演说明：去除冗余防御性表达

## 一句话

把“这段讨论读起来虚”变成一份**保留边界的逐句改稿**：删掉没有证据支撑的退让和重复免责声明，保留真正限制结论的设计边界，并给出每一处的理由、证据和数字/引用保真检查。

## 30 秒演示

```bash
python scripts/demo.py
```

合成 8 句讨论会输出：

- 7 个防御性 span：**1 个保留、5 个删除、1 个改写、0 个待定**；
- 1/1 条必要限制保留；
- 38%、82%、10 mg/L、30 min 等数字全部保真；
- `validation.json`: `ok=true`，0 errors，0 warnings。

屏幕上直接看 `revised.md` 和 `diff.patch`，再打开 `rationale.csv` 看每一句为什么删/为什么留。

## 3 分钟脚本

**0:00–0:30｜问题**

“作者改讨论时常见两种错误：一种是把‘可能需要进一步研究’这类没有证据的退让全删了，连真正的设计边界也删掉；另一种是反复加免责声明，把结论埋掉。这个任务的风险是不对称的：删错一条真实限制，可能改变论文结论；留一句空泛 caveat，只损失清晰度。”

**0:30–1:30｜运行**

```bash
python scripts/demo.py
```

指着输出：

- `1 kept, 5 removed, 1 rewritten`；
- `1/1 necessary limitation(s) retained`；
- `status: ok`，validation 0 errors。

说明“保留优先”：每个 span 先判断是否承载真实边界、数字、引用或负结果；只有确认没有证据支撑才删除。带数字或引用的删除会被 guard 拦住，宁可保留也不冒险。

**1:30–2:30｜可复核**

打开 `rationale.csv`：

- 每个 span 有类别、keep/remove/rewrite、理由、证据分；
- `diff.patch` 是可审阅的逐句差异；
- `fidelity_report.json` 检查数字、引用、必要限制，以及最终响应是否实际执行了理由表中的改动；
- `result.json` 保留原 `output_contract`，未知字段列入 `unmapped`；`--edits` 的空改动、截断或删必要限制会被拒绝并说明原因。

现场可以加一句带 `3 batches` 的 caveat，演示它被标为“blocked”而不是删除；这说明工具不是无脑去 hedge。

**2:30–3:00｜边界**

“它不判断一条限制在科学上是否完整，只判断论文里的 claim 是否被提供的材料支持；它不改论证、不补新限制、不做翻译。检测是词面+规则的，隐式 hedge 可能漏；被 block 的 span 会保留，这是有意的安全行为。”

## 评审可能追问

**这和让大模型直接润色有什么区别？**

润色模型容易把“可能”删成确定结论，也说不清为什么删。这里把判断拆成 keep/remove/rewrite 三类，删除必须有证据，数字/引用有 guard，输出逐句 rationale 和 fidelity report；同一输入可复现。

**会不会把必要的学术谨慎删掉？**

保留优先，且必要限制单独计数。合成例中 `The experiment used a single synthetic feed and did not test natural surface water` 被保留；重复的同一限制才删除。

**结果可信吗？**

合成样例只证明流程可复现；本轮优化以平台当前最佳公开评分 **81.8**（attempt **159170**，2026-12-13）为起点。正式结论以平台评分为准。

## 为什么适合获奖

- **具体问题**：讨论部分的冗余防御性表达是高频、可识别的改稿任务，直接节省作者和编辑时间。
- **可演示**：一条命令给出改稿、diff、逐句 rationale 和保真报告，30 秒能看懂。
- **有安全边界**：不是“删得越多越好”，而是保留真实限制；带数字/引用的删除会被拦住。
- **可集成**：可作为写作工具的一个 revision pass，输入 manuscript + materials，输出可审阅 diff。

## 边界与证据

- 合成样例：`examples/mini_case.json`，明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。
- 本地自测：`python scripts/selftest.py` → `SELF-TEST PASS`。
- 对抗回归：`python scripts/regression.py` → 正向 94/94、负向 184/184，共 278 项通过。
- 公开评分：历史最佳 81.8，attempt 159170（2026-12-14 快照）；当前 1.2.0 改动在配额用尽后完成，未重新评分。
- 不声称“提升论文质量”或“通过期刊评审”；只报告可复现的编辑结果。
