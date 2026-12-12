# SUBMISSION — 学术 PPT 生成与编辑（ppt-6ad93034）

作品：`academic-deck-generator-editor` Skill（2026-12 月度赛，academic-presentation 赛道）。

## 好任务

改一份已有 deck，比从零生成更容易出事：替换一句话可能把整段的字体、字号、颜色
改掉；“压缩到 8 页”可能静默删掉关键结果；改一个数字可能引入原文没有的结论；
交付时只有最终 PPT，没有 before/after，导师无法判断哪一页被改过、为什么改。
基础 Agent 常直接重写整页，原格式和未改动内容一起丢失。

这个任务值得做，因为学术 deck 往往经过多轮评审，改动必须可追踪、可回退、可复核。
Skill 把每次操作写成 before/after，把起始 deck 原样保存，对未改动形状不做任何
重写，并对“最终 deck 里出现但原文没有的数字”单独报警。

## 好作品

### 怎么用

**编辑模式**（输入含 `.pptx`）：

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work --stage prepare`
   - 盘点起始 deck，解析 task 中的 replace/shorten/title/notes/compress 指令，
     或读取 case 的 `edit_plan`；复制 `versions/v1_starting.pptx`，应用操作，
     写 `change_log.json`、`diff.md`、`grid_report.json`、`numeric_check.json`。
2. 把补充操作写入 `/app/work/edit_plan.json`（支持 `replace_text`、
   `shorten_slide`、`compress`、`set_title`、`set_notes`、`set_bullets`、
   `delete_slide`、`reorder`、`add_slide`、`normalize_grid`）。
3. `python scripts/run.py ... --stage finalize --work /app/work`
   - 合并 agent 计划并重建 deck。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 复核 deck 可打开、页数、editable text、change log、diff、grid、数字来源、
     起始副本和 preview 诚实性。

**生成模式**（无起始 deck）：从 paper/text 建 outline、校验 quote/number、生成
可编辑 deck；输出 `outline.json` 和生成日志 `G001`。

### 关键设计

- **保留优先**：只改计划点名的段落/形状；未触碰的 shape、master、layout、notes
  不重写；`versions/v1_starting.pptx` 是不可变基线。
- **操作有语义**：替换保留首个 run 的字体；缩短在词边界截断并加 `…`，不静默
  缩字号；删除/重排有范围与置换校验；未知操作标 `skipped`。
- **数字来源**：最终 deck 的每个数字必须出现在起始 deck/源文本或显式替换串中；
  否则写 `numeric_check.violations` 并在 uncertainty 中披露。
- **内容守恒**：before/after 字符数、未解释删除量；大段删除使结果 `partial`。
- **网格/字体审计**：记录每页 title/body 位置、字体族/字号、overflow 风险、
  出界形状；不通过缩字号掩盖溢出。
- **diff 可读**：`diff.md` 逐操作列 before/after，导师可直接看改了什么。
- **渲染诚实**：无 LibreOffice 写 `preview_not_rendered.json`，不冒充预览。

### 适用条件

适用于起始 deck 的定向修改，或从论文/文本生成学术 deck。不适用于品牌 master
适配（另有 Skill）、从零视觉设计、或引入源材料中不存在的结果。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成 deck/source，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 编辑操作 | 5/5 applied（替换、缩短、notes、标题、数字替换） |
| 数字来源 | 新增 `12 mg` 被标 1 个 violation，并披露 |
| 未改动内容 | 第 3 页原文完整保留 |
| 起始副本 | `versions/v1_starting.pptx` 存在 |
| 生成模式 | 从合成文本生成 6+ 页，grid 一致 |
| 无渲染器 | `preview_not_rendered.json` |
| 独立校验 `validate.py` | `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实 deck 的修改质量。
