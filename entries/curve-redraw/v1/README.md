# S05 曲线图片的数据恢复与可编辑重绘（curve-redraw）

从仅剩的论文截图/位图曲线图出发，结合 `meta.json` 的坐标刻度、轴类型、轴名称与
系列信息，恢复可辨认的数据并重绘为文字可编辑、数据对象为真实矢量的 SVG。
恢复结果是对图片的估读，不等于找回已丢失的原始测量记录。

## 目录

```text
.
├── SKILL.md               # Skill 入口（含 YAML frontmatter 与执行步骤）
├── SUBMISSION.md          # 提交说明（好任务 / 好作品 / 好效果）
├── README.md
├── digitize.py            # 平台运行时入口：digitize.py <图片> <meta.json> <输出目录>
├── references/
│   ├── method.md          # 标定、系列分离、提取与重绘规则
│   ├── output-contract.md # 产物字段与校验不变量
│   └── failure-modes.md   # 失败/降级/边界处理
├── scripts/
│   ├── digitize.py        # 与根目录 digitize.py 等价的 scripts/ 入口
│   ├── digitize_plot.py   # 旧入口别名（保持兼容）
│   ├── meta.py            # meta.json 归一化（轴/刻度/系列/绘图区）
│   ├── run.py             # 主处理：标定 → 提取 → data.csv/SVG/overlay/result
│   ├── figurekit.py       # 共享 SVG/渲染/结果契约工具
│   ├── validate.py        # 独立校验（结构错误退出 1）
│   └── selftest.py        # 合成端到端自测
└── examples/              # 仅文本的合成输入（NOT A FORMAL CASE ANSWER）
    ├── case.json / config.json   # 旧版扁平字段 + case.json 流程
    ├── meta.json                 # 新版嵌套轴对象 + 像素刻度锚点 + output_contract
    ├── line_truth.csv
    └── make_demo_plot.py         # 运行时生成 plot.png（不随包提交）
```

## 快速开始

```bash
# 1) 平台约定调用：图片 + meta.json + 输出目录
python3 digitize.py <image.png> <meta.json> <out_dir>

# 2) 也支持 2 参数（自动读取图片同目录的 meta.json）
python3 digitize.py <image.png> <out_dir>

# 3) 旧版 case.json 流程
python3 scripts/run.py --input examples/case.json --out /tmp/out

# 4) 独立校验
python3 scripts/validate.py --input <meta.json> --out <out_dir>
# 或显式：--input <meta.json> --result <out>/result.json --report <out>/validation.json

# 5) 合成自测（全部分支）
python3 scripts/selftest.py
```

合成示例复现：

```bash
cp -r examples /tmp/curve-demo && cd /tmp/curve-demo
python3 make_demo_plot.py
python3 <pkg>/digitize.py plot.png meta.json out
python3 <pkg>/scripts/validate.py --input meta.json --out out
```

## 输出

| 文件 | 说明 |
|---|---|
| `data.csv` | **平台必需**，表头固定 `series,x,y` |
| `figure.svg` | **平台必需**，文字可编辑 `<text>`，数据为真实矢量，无嵌入位图 |
| `result.json` | **平台必需**，统一结果契约（含 artifacts sha256、validation、uncertainty） |
| `figure.png` | 由 figure.svg 渲染的 300 dpi 预览 |
| `overlay.png` | 恢复几何叠回原图的核验图 |
| `digitized.csv` | 富表：含 x_px/y_px、x/y 不确定度、bar_width、y_base、note |
| `digitization_report.json` | 标定参数、tick 核对、系列统计、像素拟合指标、SVG 自检 |

## meta.json 支持范围

脚本对字段名做了大小写/下划线/连字符归一化，常见写法均可识别：

- 绘图区：`plot_box_px` / `plot_area_px` / `plot_box` / `axes_px`（列表 4 元或
  `{left,top,right,bottom}` / `{x0,y0,x1,y1}` / `{x:[l,r], y:[t,b]}`；归一化
  0–1 坐标会按图像尺寸换算）。缺失时自动检测深色矩形框。
- 坐标轴：顶层 `xlim/ylim/xscale/yscale/xlabel/ylabel`，或 `x_axis`/`y_axis`/
  `axes:{x,y}` 对象（`label`、`unit`、`min/max`、`range/lim`、`scale/type`、
  `ticks`）。对数轴用 `log`/`log10`/`对数`；高度比例纵轴用
  `height_ratio`/`ratio`/`fraction`/`proportion`/`relative`/`比例`（缺省
  `ylim=[0,1]`，底=0、顶=1）。
- 刻度：`ticks`/`xticks` 数值列表、字符串标签列表，或
  `{value,label,px}` 字典列表；`ticks_px`/`tick_positions`/`px` 提供像素锚点时
  按最小二乘拟合标定并做一致性核对。
- 系列：`series`/`curves`/`data_series`/`datasets`/`lines`/`bars`/`groups`，
  支持名称、颜色（hex/rgb/列表/matplotlib 名/中英文颜色名）、类型
  （line/bar/scatter 及中英文近义词），以及可选 `tolerance`、`max_gap_px`、
  `marker_size`、`line_width_px`。
- 可选：`case_id`、`title`、`figure_width_mm`、`show_legend`、`ground_truth`、
  `output_contract`（原样复制到 result.json 并按字段自检）。

## 依赖

Python 3.10+；numpy、Pillow、scipy（ndimage）、matplotlib；PNG 渲染优先
PyMuPDF，其次 cairosvg / rsvg-convert / inkscape（缺失仅告警）。元数据解析与
结果契约不需要第三方库即可工作。

## 验证与限制

- `scripts/selftest.py` 在临时目录生成全部位图，覆盖：旧版 case.json 流程、
  嵌套 meta + 像素刻度锚点、2 参数自动发现、对数纵轴、高度比例纵轴、自动框选 +
  刻度线标定、交叉双线 + 图例色块与曲线同列、可见断线不插值、缺坐标范围拒答。
  正常结束打印 `SELF-TEST PASS`。
- 合成样例：491 点（折线 481、竖棒 5、散点 5），折线 RMSE≈0.19，柱高/散点逐点
  正确；以上数字仅来自合成样例，不代表官方评分。
- 颜色分离假设系列颜色可区分；同色重叠、渐变/热图、3D/极坐标、误差棒像素不在
  自动恢复范围内；相邻紧贴/堆叠竖棒可能合并；线宽/抗锯齿带来约半像素以上误差。

## 参考的公开同类 Skill 思路

- StaryMoon/chart-to-editable-data-skill：显式 plot box/坐标范围、按列取中位像素、
  verification overlay 核验。https://github.com/StaryMoon/chart-to-editable-data-skill
- ClawBio/ClawBio `skills/data-extractor`：图表类型与坐标校准的通用工作流组织。
  https://github.com/ClawBio/ClawBio

本包的实现、脚本与合成测试均为独立编写；示例为合成数据，不含任何正式案例答案。
