---
name: curve-redraw
description: "S05 位图曲线/竖棒数据恢复与可编辑 SVG 重绘：输入曲线图片与 meta.json，按坐标刻度/轴类型完成像素到数值标定，分离系列，输出固定表头 data.csv（series,x,y）、可编辑 figure.svg 与 result.json；适用于科研绘图·曲线图片的数据恢复与可编辑重绘。"
version: 1.1.0
license: MIT
tags:
  - scientific-figures
  - plot-digitization
  - curve-redraw
  - svg
triggers:
  - 科研绘图·曲线图片的数据恢复与可编辑重绘 / 从曲线图片恢复数据并重绘可编辑 SVG
  - 输入为 PNG/JPG 曲线图 + meta.json（坐标刻度、轴类型、轴名称、系列名称/颜色/图表类型）
  - 需要 data.csv（表头固定 series,x,y）、figure.svg（文字可编辑、数据为真实矢量）与 result.json
inputs:
  - 曲线图片 PNG/JPG（运行时由平台提供）
  - meta.json（坐标刻度、轴类型、轴名称、系列名称/颜色/图表类型）
outputs:
  - data.csv
  - figure.svg
  - result.json
  - figure.png
  - overlay.png
  - digitized.csv
  - digitization_report.json
---

# S05 曲线图片的数据恢复与可编辑重绘

本 Skill 用确定性脚本从二维折线图/竖棒图位图中恢复可辨认的数据，并重绘为
文字可编辑、数据对象为真实矢量图元的 SVG。恢复结果是对图片的估读，不等于找回
原始测量记录；不把原位图嵌入 SVG，不补臆测点，缺失/不确定项写入报告。

## 何时使用

- 平台/任务给出 PNG 或 JPG 曲线图片 + `meta.json`（坐标刻度、轴类型、轴名称、
  各系列名称/颜色/图表类型），要求生成 `data.csv`、`figure.svg`、`result.json`。
- 适用：二维折线图、竖棒（柱状）图、散点图；横轴线性；纵轴线性、对数（log10）
  或按坐标框高度比例（height_ratio）表示；多系列按颜色区分。
- 不适用：自然照片、概念插画、3D/极坐标/热图、复杂工程图纸；不恢复被遮挡或
  越界的不可见数据；不从位图窃取原始测量记录。

## 输入

1. `<image>`：曲线图片（.png/.jpg/.jpeg/.bmp/.tif/.tiff），运行时提供。
2. `<meta.json>`：元数据。字段名可能因案例而异，脚本兼容以下常见写法（详见
   `references/method.md` 与 `references/output-contract.md`）：
   - 绘图区像素框：`plot_box_px` / `plot_area_px` / `plot_box` / `axes_px` /
     `plot_box: {left,top,right,bottom}` / `{x0,y0,x1,y1}` / `{x:[l,r], y:[t,b]}`；
     缺失时自动检测深色坐标框（`auto frame`），再失败用 8% 边距降级。
   - 坐标轴：顶层 `xlim/ylim/xscale/yscale/xlabel/ylabel` 或嵌套
     `x_axis:{label,scale|type,min|range|lim,ticks,...}`、`axes:{x:{...},y:{...}}`。
   - 刻度：`ticks`（数值或 `{value,label,px}`）、`tick_labels`、`tick_px`/
     `ticks_px`（像素锚点）、`xticks/yticks` 等；有 2 个以上像素-数值锚点时会
     用最小二乘标定并与给定轴范围交叉核对。
   - 纵轴类型：`linear` / `log`/`log10` / `height_ratio`（高度比例，缺省 ylim=[0,1]，
     底=0、顶=1）。
   - 系列：`series` / `curves` / `data_series` / `datasets` / `lines` / `bars` /
     `groups`，每项支持 `name`/`label`、`color`/`colour`/`hex`/`rgb`（含
     `tab:blue` 等 matplotlib 名、常见颜色名、中文颜色名）、
     `kind`/`type`/`chart_type`（line/bar/scatter 及中英文近义词）。
   - 可选：`title`、`figure_width_mm`、`show_legend`、`ground_truth`、
     `output_contract`（原样复制到 result.json）。
3. 如果实际 `meta.json` 使用了文档未列出的键名，阅读其内容后按上述任一格式写一份
   规范化副本（不要改动刻度/范围数值），再用规范化副本运行；不要猜坐标范围。

## 输出

全部写入 `<output_dir>`：

| 文件 | 说明 |
|---|---|
| `data.csv` | **平台必需**。表头固定 `series,x,y`，每行一个恢复点/竖棒。 |
| `figure.svg` | **平台必需**。文字为 `<text>` 可编辑；曲线/竖棒/散点为真实 SVG 矢量；不含 `<image>`/base64 位图。 |
| `result.json` | **平台必需**。含 case_id、challenge_id、status、summary、output_contract、artifacts（含 sha256）、evidence、uncertainty、missing、sources、change_records、validation、digitization_summary。 |
| `figure.png` | 由最终 figure.svg 渲染的预览（300 dpi）。 |
| `overlay.png` | 恢复几何叠回原图的核验图（逐像素目视复核）。 |
| `digitized.csv` | 富表：`series,kind,segment,x,y,x_px,y_px,x_uncertainty,y_uncertainty,bar_width,y_base,note`，每点可回查原像素。 |
| `digitization_report.json` | 标定参数（fit/tick_check/lim_source）、系列统计、像素拟合指标、SVG 自检。 |

## 工作流（按顺序执行）

1. **清点输入**：确认 `<image>` 与 `<meta.json>` 实际路径，读取 `meta.json`；
   若任务还提供 `/input/case.json`，以其 `image`/`meta` 字段为准。输出目录不存在
   时脚本会自动创建。不要修改输入文件。
2. **运行主脚本**（平台约定调用方式）：

   ```bash
   python3 /skills/weekly-skill/digitize.py <图片> <meta.json> <输出目录>
   ```

   - 也可用 `python3 /skills/weekly-skill/scripts/digitize.py <图片> <meta.json> <输出目录>`。
   - 兼容 2 参数：`digitize.py <图片> <输出目录>`（自动在图片目录寻找 `meta.json`）。
   - 兼容旧流程：`python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output`。
   - 脚本打印一行 JSON 摘要（status/points/series/unresolved/validation_ok）。
3. **检查结果**：确认输出目录包含 `data.csv`、`figure.svg`、`result.json`：
   - `data.csv` 第一行必须是 `series,x,y`；系列名与 meta 一致；每系列至少 1 行。
   - `figure.svg` 含 `<text>`（轴名、刻度、图例）与矢量图元，无 `<image>`/base64。
   - `result.json` 的 `status` 为 `ok` 或 `partial`；`partial` 时阅读
     `uncertainty`/`digitization_summary.unresolved` 了解降级原因。
   - `digitization_report.json` 的 `calibration` 给出每轴的斜率/截距/刻度锚点核对，
     `fit_metrics` 给出每系列像素召回率/fill IoU/质心包含率。
4. **独立校验**：

   ```bash
   python3 /skills/weekly-skill/scripts/validate.py --input <meta.json> \
       --result <输出目录>/result.json --report <输出目录>/validation.json
   # 或：python3 /skills/weekly-skill/scripts/validate.py --out <输出目录> --input <meta.json>
   ```

   校验 data.csv 表头/数值/范围、像素到数据坐标反算、SVG 可编辑文字/无位图/颜色/
   图例/刻度标签、产物 sha256 与 output_contract 原样保留。结构错误退出码 1。
5. **异常处理**：若状态为 `error`（如缺少坐标范围）或校验失败：
   - 读 `result.json.missing` / `uncertainty` 与 `digitization_report.json`；
   - 对照 meta.json 把缺失信息补进规范化 meta 副本（如 `xlim`/`ylim`、`plot_box_px`、
     系列颜色、`xscale`/`yscale`），再次运行第 2–4 步；
   - 仍无法确定坐标范围时如实保留 `status=error`，不生成假图、不编造数值；
   - 如多系列颜色相近，按 `references/failure-modes.md` 调整 `tolerance`
     （每系列 `tolerance` 字段）或检查互斥颜色分配报告。
6. **交付**：确保 `<输出目录>` 中 `data.csv`、`figure.svg`、`result.json` 为最终
   版本；不要改动它们的文件名。可把 `validation.json` 一并保留。

## 方法要点

- **标定**：像素框 + 轴范围构建映射；线性 `x = a*px+b`，对数在 `log10` 空间线性
  插值后取幂；高度比例纵轴 `ylim=[0,1]`（底=0，顶=1）。刻度像素锚点存在时用
  最小二乘拟合并与给定范围做一致性核对（`tick_check`）；无范围但给了刻度值且图中
  可检测到等数量刻度线时，用刻度线像素反推轴范围（`image_tick_marks`）；
  仅给刻度值时用最外刻度作为范围（`ticks_span`）并在 uncertainty 标注。
- **系列分离**：按配置颜色 RGB 距离生成掩膜（默认容差 ≤45，随系列间色距自适应
  收紧，上限取 0.48×最小色距）；多系列时按最近颜色互斥分配，避免同像素被重复
  计入；近黑中性色系列剔除坐标框 2px 边框，避免把轴线当数据。
- **线**：对掩膜做 8 连通域分块；靠近图边且宽而薄的孤立水平块（图例色块）忽略并
  记录；其余块逐列取 y 中位数（每列只属于一个块，避免图例与曲线同列时中位数被
  拉偏）；相邻块小间隔 ≤`max_gap_px`（默认 6px）拼接（如交叉遮挡），更大间隙
  分段、不跨 gap 连线并记入 unresolved；线宽由每列掩膜高度中位数估计。
- **竖棒**：连通域 bbox 顶部为柱高、中心为 x；宽度换算为数据宽度；探测黑色描边
  并纳入宽度/高度；不接触基线的极小孤立色块按图例色块忽略；柱底 `y_base` 取
  连通域底部或坐标框底。
- **散点**：连通域质心；面积远大于中位数的聚类标为合并/重叠 marker，仅给质心并
  放大不确定度，不拆成臆造点。
- **不确定度**：线性轴每点 = 半像素对应数据量；对数轴 = 半像素对应的乘性相对
  误差（`x_rel`/`y_rel`）；所有值写入报告与 `digitized.csv`，不把估计说成精确值。
- **重绘**：坐标轴范围、轴名、刻度（优先使用 meta 刻度值/标签）、系列颜色、图例
  均与 meta 对齐；`svg.fonttype=none` 保证文字为可编辑 `<text>`；固定
  `svg.hashsalt` 保证确定性；不嵌入原始位图。
- **核验**：`overlay.png` 将恢复几何按反算像素叠回原图；`fit_metrics` 报告每系列
  像素召回率/柱填充 IoU/散点质心包含率与反投影最大偏差。

## 失败处理

| 情况 | 行为 |
|---|---|
| 找不到图片 | `status=empty`，`missing=["raster image"]`，不生成假图 |
| 缺 xlim/ylim 且无刻度锚点/刻度值 | `status=error`，`missing` 指明轴；退出码 0 但校验不通过 |
| 无颜色像素 / 无系列 | `status=empty`，写明缺项 |
| 绘图区由自动框选得到 | 记录 `plot_box_source=auto frame`；无刻度锚点时 `status=partial` |
| 曲线有 gap / 合并 marker | 不插值、不拆分，写入 `unresolved` 与 `uncertainty`，`status=partial` |
| 颜色相近/重叠 | 互斥分配并报告重叠像素比例与最小色距 |
| 依赖缺失（Pillow/numpy/scipy/matplotlib） | `status=error`，summary 写明缺什么 |
| SVG 渲染器缺失 | 仍输出 figure.svg，`figure.png` 告警降级 |

## 边界与限制

- 颜色分离假设系列颜色可区分；同色重叠、渐变/热图、3D/极坐标图、误差棒像素不在
  自动恢复范围内。
- 线宽/抗锯齿带来约半个像素及以上误差；1px 级别的绝对精度受原图分辨率限制。
- 竖棒若相互紧贴/堆叠可能合并为同一连通域；散点重叠只给合并质心。
- 恢复的是图片中视觉可辨认的数据，不是原始实验记录。

## 依赖

Python 3.10+；numpy、Pillow、scipy（ndimage）、matplotlib；`figure.png` 渲染
优先用 PyMuPDF，其次 cairosvg / rsvg-convert / inkscape，均缺失时仅告警。
`scripts/meta.py` / `scripts/figurekit.py` 只依赖标准库即可完成元数据解析与校验。

## 合成示例（SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER）

`examples/` 只含文本文件；位图由脚本在临时目录生成：

```bash
cp -r examples /tmp/curve-demo && cd /tmp/curve-demo
python3 make_demo_plot.py        # 生成 plot.png 与 line_truth.csv（合成样例）
python3 <skill>/digitize.py plot.png meta.json out
python3 <skill>/scripts/validate.py --input meta.json --out out
```

`meta.json` 展示嵌套轴对象 + 像素刻度锚点 + `output_contract`；`config.json` /
`case.json` 展示旧的扁平字段 + case.json 流程。合成样例预期：491 点（折线 481、
竖棒 5、散点 5），柱高 20/35/50/40/65，散点 (0.5,11)…(8.5,27)，折线 RMSE≈0.19；
自测还覆盖对数纵轴、高度比例纵轴、自动框选+刻度线标定、交叉双线+图例色块与
曲线同列、断线与缺标定降级。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
# 输出 SELF-TEST PASS
```

自测只验证合成样例，不代表官方评分。
