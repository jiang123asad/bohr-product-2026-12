# SUBMISSION — 语义化科研作图（challenge-9562cc8d）

作品：`semantic-figure-builder` Skill（2026-12 月度赛，data-analysis 赛道）。

## 好任务

同一组数据，换个图就能讲出不同的故事：把连续分布压成均值柱状图，隐藏双峰和
离群点；把无序分类画成折线，暗示不存在的趋势；把不同量纲塞进双 y 轴；误差线
不写是 SD 还是 SEM；颜色在红绿色盲眼里不可分；输出的 SVG 文字被转成路径，
编辑时只能重画。基础 Agent 常按“图表类型菜单”选图，而不是按数据语义选图。

这个任务值得做，因为图会进入论文、幻灯片和审稿意见。一个可复核的图必须同时
说清：为什么选这个编码、x/y/分组/面板各是什么、单位在哪里、误差线代表什么、
每组 n 是多少、配色是否可访问、以及能否在矢量编辑器里继续改。Skill 把这些写进
`chart_spec.json`、`palette_check.json` 和 `caption.md`，而不是只给一张 PNG。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 读取真实表，识别 x/y/group/panel 角色，按语义选图，计算 95% CI/描述统计，
     画出可编辑 SVG + 300 dpi PNG/PDF，写 `chart_spec.json`、`data_used.csv`、
     `palette_check.json`、`caption.md`。
2. 阅读 `chart_spec.json`，确认图表类型、单位、误差线、n 和面板布局；把 brief 写入
   `/app/work/figure_brief.json`（`chart/x/y/group/panel/unit/error/title`）。
3. `python scripts/run.py ... --stage finalize --work /app/work`（或 `--brief`）
   - 合并 brief 并重画。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核 SVG 可编辑文本、无嵌入位图、数据行一致、caption 含 n/单位、调色板检查
     和饼图拒绝披露。

### 关键设计

- **语义选图**：分布→直方图/箱线/小提琴；均值比较→点图/柱状+CI；有序时间→折线
  （每组 n<3 时叠加个体点）；关联→散点；组成→堆叠柱；请求饼图时拒绝并说明理由，
  改画柱状/堆叠柱。无分组列的比较图自动把分类 x 当作分组。
- **单位与 n 可见**：轴标签写 `Outcome (unit)`；n 出现在刻度、图例（`group (n=...)`）
  或角标，caption 再写一次。
- **误差线有定义**：95% CI、SEM、SD、IQR 或 none；caption 使用实际计算的误差定义
  （无误差线的图写明 `no error bars`）。
- **色盲安全**：默认 Okabe-Ito；做绿色盲模拟、CIELAB ΔE 和灰度亮度差检查，失败
  时保留失败记录并在 `uncertainty` 中说明。
- **可编辑输出**：SVG 文字保持 `<text>`（`svg.fonttype="none"`），不嵌入 `<image>`；
  热图用 `pcolormesh` 矢量格子并关闭色条栅格化；多面板标题以 `(A)`/`(B)` 开头；
  PNG 300 dpi，PDF 矢量；柱状 y 轴范围包含全部观测点。
- **可追溯**：`data_used.csv` 只含实际绘制的行（带 `source_row`）；`chart_spec.json`
  记录分组统计、映射和拒绝理由。

### 适用条件

适用于有整洁表、需要出版级静态图的场景。不适用于交互式仪表盘、地图、网络图或
统计推断；误差线是描述性的，除非明确指定了 CI 方法。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成双面板图 | 2 panels，56 个绘制行（28 完整行 × 2 面板） |
| SVG 可编辑性 | 含 `<text>`，无 `<image>`；面板标题含 `(A)`/`(B)` |
| caption | 含 `n=`、95% CI、单位与 `Source:`，无乱码 |
| 调色板 | 绿色盲/ΔE/灰度检查通过 |
| 饼图请求 | 明确拒绝并说明理由，改画可辩护的替代图 |
| 独立校验 `validate.py` | `ok: true`，0 errors |

本地还人工查看了 demo 的两面板图（柱状+CI、折线+个体点），轴单位、n 标签和
离群点显示正常；这不是平台评分。
