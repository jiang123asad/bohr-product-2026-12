# SUBMISSION — 论文转学术汇报（ppt-c7b80f0d）

作品：`paper-to-academic-deck` Skill（2026-12 月度赛，academic-presentation 赛道）。

## 好任务

把论文变成汇报，难点不是“提取摘要”，而是**不编**。基础 Agent 常见的输出是：
把摘要改写成 10 条 bullet，数字和原文对不上，图注被当成结果， limitation 被
省略，每一页塞 6 条信息；讲者拿到 deck 后仍要逐页核对，甚至不知道某个数字是
论文里的还是模型补的。

这个任务值得做，因为学术 deck 的每个数字都要能被审稿人/导师回指到原文。
一个可复核的 deck 必须同时满足：每页只讲一件事；每条结果有页码和原文；每个
数字在该页出现；限制不被隐藏；讲者备注能直接用于排练。Skill 把这些写进
`evidence_map.json`，而不是只给一份看起来漂亮的 PPT。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare --work /app/work`
   - 读取真实 PDF 文本层，提取章节、图注、结果句；按 title→question→approach→
     result→interpretation→limitations→takeaways 组稿；逐页校验 quote/number；
     写 `deck.pptx`、`outline.json`、`evidence_map.json`、`speaker_notes.md`。
2. 读 `outline.json` 和 `evidence_map.json`，把 narrative 修改写入
   `/app/work/outline.json`（保留每条 `quote` 和 `page`）。
3. `python scripts/run.py ... --stage finalize --work /app/work`
   - 重新校验并重建 deck。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核 deck 可打开、页数/notes、页码锚点、evidence map、数字拒绝披露和
     preview 诚实性。

### 关键设计

- **页码锚点**：每页 `anchor.page`；每条 bullet 有逐字 `quote` 和 page。
- **数字校验**：从 bullet/message 抽取数字 token，要求在该页原文出现；失败则
  withhold bullet；result 页 headline 失败则整页删除并披露。
- **一页一消息**：result 页 headline 是原文结果句，支撑 bullet 只放同页的图注或
  同义词重叠的细节，不把第二个结果塞进来。
- **图不造**：只在图注页提取嵌入图；提取不到就按 label/page 引用并说明，不用
  生成图替代。
- **可编辑 + notes**：真实文本框/占位符、bullet 格式、每页 speaker notes、页脚
  `Source: p. N`。
- **渲染诚实**：没有 LibreOffice 就写 `preview_not_rendered.json`，不冒充预览；
  PPTX 会用 python-pptx 重新打开检查。
- **扫描版 PDF**：无文本层 → `partial`，不生成 deck。

### 适用条件

适用于有文本层的论文 PDF（或 Markdown/文本）和固定 audience/time/slide count 的
学术汇报。不适用于扫描件 OCR、文献综述、品牌模板适配（另有 Skill）或需要
生成论文中不存在的结果。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成论文，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成 PDF | 4 页，生成 8 页 deck |
| 角色序列 | title → question → approach → 2 results → interpretation → limitations → takeaways |
| 数字校验 | 结果句 `23%`、`p=0.004`、`n=48` 均在锚点页出现 |
| speaker notes | 每页非空 |
| deck 可编辑 | python-pptx 重新打开，页数与 outline 一致 |
| 无渲染器 | 写 `preview_not_rendered.json`，不声称已渲染 |
| 空白 PDF | `status: partial`，不生成 deck |
| 独立校验 `validate.py` | `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实论文的汇报质量。
