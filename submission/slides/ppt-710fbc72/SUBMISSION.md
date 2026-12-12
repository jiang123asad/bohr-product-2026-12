# SUBMISSION — 学术模板与版式适配（ppt-710fbc72）

作品：`academic-template-adapter` Skill（2026-12 月度赛，academic-presentation 赛道）。

## 好任务

“套模板”不是把内容粘进一个空白 PPT。真实模板有母版、多个 layout、不同类型的
占位符、主题字体和主题色；基础 Agent 常见的做法是新建一个默认 deck，手动改字号、
用近似色代替品牌色，结果母版没继承、版式不对、文字溢出、深色文字压在深色背景上，
而且给不出一页一页的 layout 记录。

这个任务值得做，因为学术汇报往往必须使用会议/课题组的模板，模板合规和可读性
是硬要求。一个可复核的适配必须同时满足：每页确实使用模板的 layout；标题/正文
占位符映射正确；字体和颜色来自主题而不是随手指定；溢出有处理而不是缩到 7 pt；
对比度有计算；每个决定都能在 layout report 里查到。Skill 把这些写进
`template_inventory.json` 和 `layout_report.json`。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work`
   - 打开真实 `.pptx` 模板，盘点 master/layout/placeholder/主题字体/主题色；读取
     content model（`case.slides`、`content_model` 或从 paper 提取），按角色选
     layout，填占位符，做溢出/对比度检查，写 `deck.pptx`、`template_inventory.json`、
     `layout_report.json`、`content_model.json`。
2. 读 `layout_report.json`：每页 layout、占位符/fallback、字号、overflow、contrast、
   split；把内容修改写入 `/app/work/content_model.json`。
3. `python scripts/run.py ... --stage finalize --work /app/work`
   - 合并 content model 并重建。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 复核每页 layout 来自模板、字体/颜色合规、contrast/overflow/fallback 披露、
     content model 和 preview 诚实性。

### 关键设计

- **模板是唯一来源**：`Presentation(template)`，只用它的 `slide_layouts`；不导入
  外来 master，不替换主题。
- **角色→layout 评分**：按占位符类型、名称提示和可用面积选 title/content/section/
  picture；没有合适 body 占位符时用 content margin 内的 textbox，并记 fallback。
- **品牌字体/颜色**：标题用主题 major font，正文用 minor font；文字颜色取主题
  dark 色中对比度最高者；不引入临时调色板。
- **溢出处理**：从基础字号逐级降到 13 pt 下限；仍溢出则用同一 layout 拆 continuation
  slide（标题加 `(cont.)`），不继续缩小到不可读。
- **对比度**：按 slide→layout→master→theme lt1 解析背景，计算 WCAG ratio；正文
  <4.5:1 或大标题 <3:1 标 failure，不偷偷反转品牌色。
- **占位符清理**：删除未使用的空占位符（保留 date/footer/slide number），填页码。
- **逐页报告**：layout、placeholder、fallback、font size、overflow、contrast、
  split、background source 全部落盘。

### 适用条件

适用于已有品牌模板/master 和结构化内容（outline/paper/slides）的适配。不适用于
无模板的从零设计、修改已有 deck 的内容（另有编辑 Skill）或生成模板中不存在的
品牌资产。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成模板/内容，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 模板盘点 | 4+ layouts，master 背景与主题色可读 |
| 主题字体 | `Georgia` / `Verdana`，deck run 实际使用 |
| 主题色 | 13 个颜色解析 |
| 版式来源 | 6/6 slides 使用模板 layout |
| 对比度 | 每页计算，0 failure |
| 无模板用例 | `status: partial`，不生成 deck |
| 独立校验 `validate.py` | `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实模板的适配质量。
