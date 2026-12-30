# 提交说明：S01 XRD 双面板图稿自查与修复

## 好任务

面向约定双面板模板的 XRD 图稿包：输入 `figure.svg`、`data.json`、`figure.png`（可选
`tools/svg2png.py`），输出修复后的 `figure.svg`、重导出的 `figure.png`、逐元素
`issues.json` 与统一 `result.json`。典型场景是论文拼图阶段把峰位标注、样品名、PDF 标准
卡片编号、图例/曲线颜色、坐标刻度、字号与上下标标错，需要在不改动实验曲线的前提下
逐项找出并修复。明确不处理：未知物相自动鉴定、晶体结构分析、任意科研图重绘、实验曲线
数据本身的修改；没有 `data.json` 时只做通用排版检查并降级为 `partial`。

这个任务值得做，是因为它把“看图校对”变成可复现的确定性流程：每个结论都能追溯到
`data.json` 字段与 SVG 元素 id，修复前后有几何哈希、元素 id 与文字数量不变量，便于
批量图稿生产和机器复核。

## 好作品

- **双入口与兼容**：根目录 `fix_figure.py` 按评测契约调用；`scripts/fix_figure.py`
  自动识别精确模板 id 并分发到 `scripts/template_fix.py`，旧版通用样例继续走
  `scripts/run.py`，保留原有 `selftest.py` 与 `validate.py`。
- **模板级判定**：按固定 id 直接核对，不靠模糊猜测：
  `curve-a/b{i}`、`sticks-{i}`、`card-{i}`、`name-{i}`、`plabel-{i}-{j}`、
  `legend-{i}`、`leghandle-{i}`、`xtick-a/b{k}`、`xlabel-a/b`、`ylabel-a/b`、`panel-a/b`。
- **坐标标定**：从分图边框/曲线端点与 `panels.a/b.x_range` 建立 `x <-> 2θ` 映射；
  按几何包含自动判断 `sticks` 与 `plabel` 所属分图。
- **数据驱动修复**：峰位数值/位置、样品名、卡片名与竖线、颜色多数一致、刻度
  位置反算与等间距判别、字号 6–8 pt（兼容物理 pt 与声明值两种模板写法）、化学式
  下标与 PDF 卡片号非下标、文字重叠/压线/出界。
- **不变量**：曲线 `d`/`points` 字节级不变（只允许改 stroke 颜色）；不增删 `<text>`；
  不增删元素 id；不改变画布尺寸；PNG 只从最终 SVG 以 300 dpi 重新渲染并写入 dpi 元数据。
- **可复核输出**：`issues.json` 为 `{element, problem, fix}` 数组；`result.json` 记录
  产物 sha256、来源、change_records、checks 与 validation；同一元素多问题合并为一条。

## 好效果

以下均为本包内实际运行的自测，不是官方评分：

1. `examples/template/` 合成单栏双面板样例（2 样品、5 个峰位标注、8 根卡片竖线），
   预置 11 项图稿错误与 150 dpi 输入 PNG。运行
   `python -X utf8 fix_figure.py <case> <out>` 后 `issues.json` 恰为 12 个元素：
   `plabel-1-1`、`plabel-2-2`、`name-2`、`card-1`、`card-2`、`leghandle-2`、
   `curve-b1`、`xtick-b3`、`sticks-2`、`legend-1`、`panel-b`、`figure.png`；
   所有错误被修复且无多余记录。
2. 输出 `figure.png` 实测 981×827 px、dpi=299.9994、`981/299.9994*2.54=8.306 cm`
   （`width_cm=8.3`，像素取整误差内）；`figure.svg` 曲线几何哈希、元素 id 集合、
   `<text>` 数量均保持不变。
3. 对修复后的输出再跑一遍：`issues.json=[]` 且 `figure.svg` 字节一致（幂等、无二次误报）；
   对 `figure_clean.svg` + 300 dpi PNG 跑：`issues.json=[]`。
4. 边界回归：把 `card-1` 的 PDF 编号包进 `<tspan baseline-shift="sub">`，仅报
   `card-1` 并恢复为正常卡片号；另测样品名移出画布、刻度位置移动、样品名/卡片/图例
   颜色错误、图例文字互换、峰位标签下压、字号 5.5 pt，均只命中对应元素。
5. 旧版 `python -X utf8 scripts/selftest.py` 仍返回 `SELF-TEST PASS`；
   `python -X utf8 scripts/selftest_template.py` 返回 `TEMPLATE SELF-TEST PASS`。

仍会失败或有限制的情况：文字 bbox 用 Arial/DejaVu 字宽近似，旋转文本或特殊字体回退
可能有偏差；两个自由文本（如两个卡片）相互重叠且都无法用数据锚点判断谁被移动时，
为避免误报会选择不自动归因；不识别未知物相，不修改实验曲线，不联网校验 PDF 卡片。
