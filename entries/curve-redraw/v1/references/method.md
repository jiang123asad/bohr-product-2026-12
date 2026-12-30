# 方法说明：S05 曲线图片的数据恢复与可编辑重绘

## 目标

从二维折线图/竖棒图位图恢复可辨认的数据，输出平台要求的 `data.csv`
（表头固定 `series,x,y`）、文字与数据对象均可编辑的 `figure.svg`，以及
`result.json`、`figure.png`、`overlay.png`、`digitized.csv`、
`digitization_report.json`。

## 输入与归一化

`scripts/meta.py` 对 `meta.json`/`config.json` 做键名归一化（忽略大小写、下划线、
连字符），接受：

- 绘图区：`plot_box_px`/`plot_area_px`/`plot_box`/`axes_px` 等，值可为
  `[left,top,right,bottom]`、`{left,top,right,bottom}`、`{x0,y0,x1,y1}`、
  `{x:[l,r], y:[t,b]}`，或 0–1 归一化坐标（按图像尺寸换算）。缺失时自动检测
  深色矩形框；再失败用 8% 边距并标记 `image-bounds fallback`。
- 坐标轴：顶层 `xlim/ylim/xscale/yscale/xlabel/ylabel` 或 `x_axis`/`y_axis`/
  `axes:{x,y}` 对象（`label`、`unit`、`min/max`、`range/lim`、`scale/type`、
  `ticks`、`tick_px`/`ticks_px` 等）。`label` 与 `unit` 合并为 `label (unit)`。
- 轴类型：`linear`；`log`/`log10`/`对数`；纵轴 `height_ratio`/`ratio`/`fraction`/
  `proportion`/`relative`/`比例`（按坐标框高度比例，缺省 `ylim=[0,1]`，底=0，
  顶=1）。
- 刻度：数值列表、字符串标签列表、`{value,label,px}` 字典列表，或
  `values` + `positions` 校准对。
- 系列：`series`/`curves`/`data_series`/`datasets`/`lines`/`bars`/`groups`，支持
  名称、颜色（hex/rgb/列表/matplotlib 名/中英文颜色名）、图表类型
  （line/bar/scatter 及中英文近义词），及 `tolerance`、`max_gap_px`、
  `marker_size`、`line_width_px`、`alpha`、`edgecolor`。系列缺色时按图内主色顺序
  赋值并在 `uncertainty` 说明；完全无系列配置时对高饱和像素做颜色聚类取主色。
- 可选：`case_id`、`title`、`figure_width_mm`、`show_legend`、`ground_truth`、
  `output_contract`（原样复制到 result.json）。

## 标定

1. 优先使用「像素框 + 轴范围」建立映射：
   - 线性：`value = a*px + b`，x 轴 `a>0`，y 轴 `a<0`（像素 y 向下）。
   - 对数：在 `log10` 空间建立 `t = a*px + b`，`value = 10^t`；要求范围 >0。
   - 高度比例：等价于线性 `ylim=[0,1]`。
2. 若刻度带像素锚点（≥2 个不同像素且数值有效），用最小二乘拟合 `a,b`：
   - 与给定轴范围一致（相对误差 ≤5% 或相对跨度 ≤2%）时采用刻度锚点映射，
     `lim_source="meta_limits+tick_anchors"`，并记录 `tick_check`；
   - 不一致时采用给定轴范围并注明；给定范围缺失时用刻度拟合外推轴边界
     （`lim_source="tick_anchors"`）。
3. 无像素锚点且无轴范围，但提供刻度值：先尝试检测轴框上的刻度线像素
   （仅取低饱和暗像素，排除彩色数据与网格线；数量与刻度数完全一致才接受），
   用刻度线中心拟合（`lim_source="image_tick_marks"`）；否则用最外刻度作为范围
   （`ticks_span`）并在不确定度中标注。
4. 仍无范围则拒绝：`status=error`，`missing` 指明 `xlim`/`ylim`，不猜测。
5. 每点不确定度：线性轴 = 半像素对应数据量 `|a|/2`；对数轴为乘性相对误差
   `10^(|a|/2)-1`（在代表值处换算数值）。报告与 `digitized.csv` 均记录。

## 系列分离

- 将配置颜色转为 RGB，计算绘图区内每像素到各系列颜色的欧氏距离。
- 容差：系列显式 `tolerance` 优先；否则默认 45，多系列时随最小色距自适应收紧为
  `clamp(0.48×min_color_dist, 22, 45)`。
- 多系列时按最近颜色互斥分配（仅当该像素在本系列容差内且不更接近其它系列），
  避免同一像素进入多个系列；报告 `color_overlap_fraction_within_45rgb` 与
  `min_inter_series_color_distance`。
- 近黑中性色系列（如黑色曲线）剔除坐标框 2px 边框；彩色系列不受影响。
- 若某系列无任何命中像素，记入 `unresolved`，该系列 points=0。

## 形状提取

- **线**：对掩膜做 8 连通域分块；靠近图边、宽而薄的孤立水平块按图例色块忽略并
  记录；其余块逐列取掩膜 y 中位数（每列只属于单个连通块，图例色块与曲线同列时
  不会把中位数拉偏）；相邻块间隔 ≤`max_gap_px`（默认 6px，可覆盖交叉遮挡）拼接，
  更大间隙分段、不跨 gap 连线并写入 `unresolved`。线宽取每列掩膜像素数中位数。
  像素召回率 = 每列掩膜像素落在恢复中位线 `max(2, 线宽/2+1.5)` 像素半径内的比例。
- **竖棒**：连通域标记，过滤面积 <6、宽 <2px 或高 <2px 的噪声；过滤远离基线、
  高 ≤3px 的细水平图例块；连通域 bbox 顶部为柱高（探测顶部黑色描边则上移 1px）、
  水平中心为 x；两侧黑色描边纳入宽度；柱宽按标定换算为数据宽度；柱底取连通域
  底部或坐标框底。柱内填充 IoU = 连通域像素数 / bbox 面积。
- **散点**：连通域质心；面积 >max(4×中位面积, 30) 的聚类标为合并/重叠 marker，
  仅给质心并放大不确定度 2 倍，不拆成多个臆造点；直径取 bbox 长边中位数；
  质心包含率 = 距质心 `直径/2+0.75` 像素内的像素比例。

## 输出

- `data.csv`：表头固定 `series,x,y`；按系列顺序、线按段与 x 排序、柱/散点按 x
  排序；数值 8 位有效数字，靠近轴范围端点的浮点噪声吸附到端点。
- `digitized.csv`：`series,kind,segment,x,y,x_px,y_px,x_uncertainty,
  y_uncertainty,bar_width,y_base,note`，每条记录可回查原像素。
- `figure.svg`：matplotlib 重绘，`svg.fonttype=none`（文字为 `<text>`），固定
  `svg.hashsalt`（确定性），无 `<image>`/base64；轴范围、刻度（优先使用 meta 的
  刻度值与标签）、轴名、标题、图例、系列颜色与线宽/标记大小对齐原图与元数据；
  保存后重新解析自检文字/矢量/颜色/无位图。
- `figure.png`：由最终 `figure.svg` 经 PyMuPDF/cairosvg/rsvg-convert/inkscape
  渲染（300 dpi）。
- `overlay.png`：把恢复点/柱/标记按反算像素叠回原图，供逐项目视复核。
- `digitization_report.json`：图像尺寸、绘图区来源、轴标定参数与 tick 核对、
  系列统计与不确定度、像素拟合指标、SVG 自检、ground truth RMSE（若提供）。
- `result.json`：标准结果契约 + `digitization_summary`；`output_contract` 原样
  保留，识别键映射到产物，未知键在 `contract_compliance.unmapped` 列出。

## 不确定度与可复现性

- 所有坐标/像素结果带半像素量化不确定度；对数轴为乘性；不把抗锯齿/线宽误差
  说成零。缺失字段、自动框选、刻度范围推断、图例色块忽略、颜色重叠、gap、
  合并 marker 均写入 `uncertainty` / `unresolved`。
- 不使用随机数；SVG 固定 hashsalt，去掉时间戳；同输入产生同数据与同图。
- 图像解析与元数据解析只读原件；不修改输入文件，不联网，不写凭证。
