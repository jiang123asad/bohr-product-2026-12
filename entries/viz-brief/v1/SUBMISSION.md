# SUBMISSION — 语义化科研作图（challenge-9562cc8d）

作品：`semantic-figure-builder` Skill（2026-12 月度赛，data-analysis 赛道）。

## 好任务

同一组数据，换个图就能讲出不同的故事：把连续分布压成均值柱状图，隐藏双峰和
离群点；把无序分类画成折线，暗示不存在的趋势；把不同量纲塞进双 y 轴；误差线
不写是 SD 还是 SEM；颜色在红绿色盲眼里不可分；输出的 SVG 文字被转成路径，
编辑时只能重画。基础 Agent 常按“图表类型菜单”选图，而不是按数据语义选图。

这个任务值得做，因为图会进入论文、幻灯片和审稿意见。一个可复核的图必须同时
说清：为什么选这个编码、x/y/分组/面板各是什么、单位在哪里、误差线代表什么、
每组 n 是多少、配色是否可访问、异常值怎么处理、以及能否在矢量编辑器里继续改。
Skill 把这些写进 `chart_spec.json`、`palette_check.json`、`caption.md` 和
`audit.json`，并在一个产物里给出逐图证据定位与契约自检，而不是只给一张 PNG。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 读取真实表，识别 x/y/group/panel 角色，按语义选图，计算 95% CI/描述统计，
     标出离群候选与剔除行，画出可编辑 SVG + 300 dpi PNG/PDF，写
     `chart_spec.json`、`data_used.csv`、`palette_check.json`、`caption.md`、
     `audit.json`。
2. 阅读 `chart_spec.json`，确认图表类型、单位、误差线、n、离群点与面板布局；把
   brief 写入 `/app/work/figure_brief.json`（`chart/x/y/group/panel/unit/error/title`）。
3. `python scripts/run.py ... --stage finalize --work /app/work`（或 `--brief`）
   - 合并 brief 并重画。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核 SVG 可编辑文本、无嵌入位图、面板编号、PNG dpi、数据行与
     `source_row` 逐行对应、caption 含 n/单位/误差定义、调色板检查和饼图拒绝披露。
5. `python scripts/audit.py --input /input/case.json --out /app/output`
   - 重跑独立审计（run.py 已自动生成 `audit.json`，可在人工修改后复跑）：
     output_contract 逐字段自检清单、逐面板证据定位（caption 段号、SVG 面板字母、
     `data_used` 行数与 `source_row` 区间、源表列）、由 `data_used.csv` 重算的
     n/均值/SD/误差界与 `chart_spec.json` 回查、单位回查（列头/规格/caption/SVG
     轴标）、导出回查（PNG pHYs dpi、SVG 与 PNG 物理宽度、PDF 字体嵌入）、
     异常与不确定单列。

### 关键设计

- **语义选图**：分布→箱线/小提琴/直方图；均值比较→点图/柱状+CI；有序时间→折线
  （每组 n<3 时叠加个体点）；关联→散点；组成→堆叠柱；饼图请求一律拒绝并说明理由，
  改画柱状/堆叠柱。无分组列比较图自动把分类 x 当作分组并记录 `group_source`。
- **单位与 n 可见**：轴标签写 `Outcome (unit)`；未知单位写 `unit unknown`；n 出现在
  刻度、图例（`group (n=...)`）或面板副标题，caption 再写一次。
- **误差线有定义**：95% CI、SEM、SD、IQR 或 none；n=1 不画误差线并说明；caption
  使用实际计算出的误差定义。
- **色盲安全**：默认 Okabe-Ito；做绿色盲模拟、CIELAB ΔE 和灰度亮度差检查；失败
  时换调色板/形状/线型，并保留失败记录。
- **可编辑、全矢量**：SVG 文字保持 `<text>`（`svg.fonttype="none"`）；热图改用
  `pcolormesh` 矢量格子并关闭色条栅格化，SVG/PDF 不嵌 `<image>`；PNG 300 dpi，
  PDF 嵌入 Type 42 字体。
- **面板编号在图内**：多面板图标题以 `(A)`、`(B)` 开头，caption 同步。
- **异常不静默**：缺失/非数值/非有限值按 `列:原因` 记入 `anomalies.excluded_rows`；
  组内 Tukey 1.5×IQR 离群候选记入 `anomalies.outlier_candidate`，保留并绘制，
  不自动删除；柱状图 y 轴范围包含全部个体点，离群点不会被裁掉；重复行计数并提示确认。
- **降级有说明**：matplotlib 缺失、渲染失败或导出失败时写 `degraded`、`missing`
  与说明性 caption，`status: partial`，审计以 warning 记录缺失产物。
- **可追溯**：`data_used.csv` 每行带 `source_row`；`chart_spec.json` 记录源文件/
  表/列/sha256、分组统计、离群点、色标范围与拒绝理由；`result.json` 带逐面板
  `evidence` 与 `audit` 摘要；`validation` 同步审计结论。

### 适用条件

适用于有整洁表、需要出版级静态图的场景。不适用于交互式仪表盘、地图、网络图或
统计推断；误差线是描述性的，除非明确指定了 CI 方法；不画显著性括号；离群筛查是
启发式，需人工确认。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | 31 项 PASS，`SELF-TEST PASS` |
| 合成双面板图 | 2 panels，56 个绘制行（28 完整行 × 2），4 处剔除 |
| 面板编号 | SVG 含 `(A)`、(B) 且图注对应 |
| SVG 可编辑性 | 含 `<text>`，无 `<image>`；热图同样无 `<image>` |
| caption | 含 n、95% CI 和单位；无乱码字符 |
| PNG dpi | `pHYs` 报告 300 dpi |
| 调色板 | 绿色盲/ΔE/灰度检查通过 |
| 离群候选 | 第 18 行 DrugA 45.0 mg/L 被标出、保留并绘制 |
| 饼图请求 | 明确拒绝并说明理由，改画可辩护的替代图 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 独立审计 `audit.py` | `ok: true`，0 errors，0 warnings，92 项检查 |
| 篡改测试 | 改动 `data_used.csv` 一个数值后审计报 `panel:A:source-rows` 错误 |
| 其他图表变体 | bar/line/box/dot+SD/scatter/heatmap/stacked/histogram/降级路径均 audit ok |

本地还人工查看了合成两面板图（柱状+CI、折线+个体点）：面板字母、轴单位、n 标签
和 45.0 离群点均可见；这不是平台评分。导出元数据检查与最终自查清单的写法参考了公开
Skill [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/blob/main/skills/scientific-visualization/SKILL.md)（MIT），未复制其代码。
