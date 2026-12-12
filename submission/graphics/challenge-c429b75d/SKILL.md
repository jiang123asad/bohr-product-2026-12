---
name: raster-plot-digitization
description: "S05 位图数据复原与可编辑重建：只有论文截图/位图，需要恢复曲线、柱、散点的数值，输出可编辑 SVG 与 CSV，并标注不确定点。"
version: 1.0.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - 只有论文截图/位图，需要恢复曲线、柱、散点的数值，输出可编辑 SVG 与 CSV，并标注不确定点。
  - 科研图稿批量生产
  - 需要可复现的确定性基线 + 不确定度报告
inputs:
  - case.json
  - 图稿包/数据文件（见下文）
outputs:
  - figure.svg
  - figure.png
  - result.json
---

# S05 位图数据复原与可编辑重建

## 何时使用

只有论文截图/位图，需要恢复曲线、柱、散点的数值，输出可编辑 SVG 与 CSV，并标注不确定点。

## 输入

栅格图 PNG/JPG/TIFF + 标定 JSON（绘图区像素框、xlim/ylim、线性/对数轴、系列颜色/类型）。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```

任务专用入口：`scripts/digitize_plot.py`；也可直接用 `scripts/run.py`。

## 输出

`figure.svg`、`figure.png`、`digitized.csv`、`digitization_report.json`、`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 标定
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 标定
- `plot_box_px=[left,top,right,bottom]`（或 `axes` 字典）；缺失时自动检测深色矩形框，失败则用图像 8% 边距并标记 `image-bounds fallback`。
- 线性：`x=xmin+(px-x0)/(x1-x0)*(xmax-xmin)`；`y=ymin+(y1-py)/(y1-y0)*(ymax-ymin)`。
- 对数轴：在 log10 空间插值后取 10 的幂。
- 每点不确定度 = 半个像素对应的数据量；不把抗锯齿/线宽误差说成零。

### 系列提取
- 按配置颜色 RGB 距离阈值（默认 45）生成掩膜；无配置时对高饱和像素做颜色聚类，取前 6 个主色。
- 线：逐列取掩膜 y 中位数；列间断 >`max_gap_px` 分段；不跨 gap 连线，报告 `unresolved`。
- 柱：连通域标记，过滤小噪声；每个连通域 bbox 顶部为柱高、中心为 x；宽度换算为数据宽度。
- 散点：连通域质心；面积远大于中位数的聚类标为“合并/重叠 marker”，只给质心并提高不确定度。

### 输出
- CSV：`series,kind,segment,x,y,x_px,y_px,x_uncertainty,y_uncertainty,note`。
- SVG：按提取点重绘线/柱/散点，轴范围与标定一致，图例可编辑；不嵌入原始位图。
- 报告：图像尺寸、绘图区来源、标定、系列点数/段数/像素数、未解决项、可选 ground truth RMSE。

## 修复规则

- 只恢复可见数据；不补被遮挡/越界的点。
- 线断点保持断开；柱被遮挡时只报可见顶部；重叠 marker 不拆成多个臆造点。
- 自动检测绘图区只作为降级，`status=partial`，并报告来源。
- xlim/ylim 缺失时拒绝出图，不猜坐标范围。

## 失败处理

- 无图像：`status=empty`。
- 缺 xlim/ylim：`status=error`，`missing` 指明。
- 无颜色像素：`status=empty`。
- 有 gap/合并 marker：`status=partial`，逐项 unresolved。
- 绘图区自动检测：`status=partial`。

## 边界与限制

颜色分离假设系列颜色可区分；同色重叠、渐变/热图、3D 图、误差棒像素不在自动恢复范围内；线宽/抗锯齿带来约半个像素以上误差。

## 依赖

Python 3.10+；Pillow、numpy、scipy（ndimage）、matplotlib。PNG 渲染需要 PyMuPDF 等。

## 合成示例

自测运行时生成 600×400 位图：蓝线 y=70+2x、5 根橙柱 [20,35,50,40,65]、5 个绿点；标定 [80,40,560,340]、xlim 0–10、ylim 0–100。恢复 491 点（线 481、柱 5、散点 5），柱高与散点坐标逐点正确，线 RMSE 0.194；自动框选 partial；人为断线得到 ≥2 段并报 gap；缺 xlim 时 error。`SELF-TEST PASS`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
