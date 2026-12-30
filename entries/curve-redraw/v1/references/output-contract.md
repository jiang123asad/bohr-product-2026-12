# 输出契约：S05 曲线图片的数据恢复与可编辑重绘

## 平台必需产物

| 文件 | 内容 | 硬性要求 |
|---|---|---|
| `data.csv` | 恢复的数据表 | 表头固定 `series,x,y`（UTF-8，无 BOM）；每行一条恢复点/竖棒；数值有限且在轴范围内 |
| `figure.svg` | 可编辑矢量重绘图 | 文字为 `<text>` 可编辑；数据为真实 SVG 图元；禁止 `<image>`/base64 嵌入原位图 |
| `result.json` | 平台统一结果契约 | 见下；`case_id`、`status` 必填；`output_contract` 原样复制 |

## 补充产物（便于复核）

| 文件 | 内容 |
|---|---|
| `figure.png` | 由最终 `figure.svg` 渲染的 300 dpi 预览 |
| `overlay.png` | 恢复几何按反算像素叠回原图的核验图 |
| `digitized.csv` | 富表：`series,kind,segment,x,y,x_px,y_px,x_uncertainty,y_uncertainty,bar_width,y_base,note` |
| `digitization_report.json` | 标定参数、tick 核对、系列统计、像素拟合指标、SVG 自检、ground truth RMSE |

## data.csv 约定

- 表头恰好三列：`series,x,y`。
- `series` 必须与 meta 中系列名称一致；每个有数据的系列至少 1 行。
- 折线：每个图像列一个点（或每个分段各列一点），按 x 递增；不跨 gap 插值。
- 竖棒：每根柱一行，`x` 为柱中心，`y` 为柱顶数值。
- 散点：每个 marker 一行，`x,y` 为质心坐标。
- 数值 8 位有效数字；浮点噪声在轴端点处吸附到端点值。

## figure.svg 约定

- 坐标轴范围 = 标定得到并显示在报告中的 `xlim`/`ylim`；对数轴用对数刻度；
  高度比例纵轴按 0–1 线性刻度显示。
- 刻度：meta 提供刻度值与标签时原样使用（过滤到轴范围内）；否则线性轴自动取
  ~5 个 nice ticks，对数轴取 10 的整数幂并按普通数字文本输出（非路径字形）。
- 轴名称、标题、图例文本与系列颜色、柱填充色、线/标记颜色与 meta 对齐。
- 图中不含 `<image>` 元素与 `data:image`；文字为 `<text>`；曲线/柱/散点为
  `<path>`/`<rect>` 等矢量图元。
- 同输入产生同 SVG（固定 `svg.hashsalt`，metadata 不含日期）。

## result.json 最小字段

```json
{
  "case_id": "...",
  "challenge_id": "challenge-c429b75d",
  "skill_version": "1.1.0",
  "status": "ok | partial | empty | error",
  "summary": "一句话结果",
  "output_contract": { },
  "artifacts": [
    {"path": "data.csv", "kind": "csv", "sha256": "...", "bytes": 123},
    {"path": "figure.svg", "kind": "svg", "sha256": "...", "bytes": 456}
  ],
  "evidence": [{"claim": "...", "source": "...", "locator": "..."}],
  "uncertainty": [ ],
  "missing": [ ],
  "sources": [{"path": "...", "sha256": "...", "status": "ok|missing"}],
  "change_records": [{"at": "...", "action": "digitize_raster", "version": "1.1.0"}],
  "validation": {"ok": true, "errors": [], "warnings": [], "checks": []},
  "contract_compliance": {"present": true, "filled": [], "unmapped": []},
  "digitization_summary": {
    "plot_box_px": [ ],
    "plot_box_source": "config | auto frame | image-bounds fallback",
    "xlim": [ ], "ylim": [ ], "xscale": "linear|log", "yscale": "linear|log",
    "y_axis_mode": "linear | log | height_ratio",
    "series": [ ],
    "points": 0,
    "unresolved": [ ],
    "fit_metrics_global": { },
    "outputs": { }
  }
}
```

## 状态语义

- `ok`：核心产物齐全（data.csv/figure.svg/result.json），独立校验通过，无未解决项，
  标定来自 meta 或刻度锚点/刻度线。
- `partial`：核心产物存在，但有标注/框选/刻度范围推断降级或未解决项（gap、合并
  marker、缺色系列等）；原因写入 `uncertainty`/`unresolved`。
- `empty`：没有可用输入（无图片/无数据像素/无系列）；不生成假图。
- `error`：输入不可读、缺少坐标范围等结构错误；写 `result.json`，不生成假产物。

## 契约处理

- meta/case 中的 `output_contract` **原样复制**到 `result.json`。
- 识别键映射：`case_id`、`status` 直接用结果字段；`data_csv`→`data.csv`；
  `figure_svg`→`figure.svg`；`figure_png`→`figure.png`；`digitized_csv`→
  `digitized.csv`；`report`→`digitization_report.json`；未知键保留 `null` 并在
  `contract_compliance.unmapped` 列出。
- 不擅自改契约键名，不把未产出的文件写进 `artifacts`。

## 独立校验（validate.py）

- `result.json`：存在、`case_id`、状态枚举、`output_contract` 原样、artifact 存在与
  sha256。
- `data.csv`：表头 == `["series","x","y"]`；行数 == 报告 `points`；全行数值有限；
  系列名在报告中；x/y 落在轴范围内；每个系列都出现。
- `digitized.csv`：行数一致；用报告中的标定参数把 `x_px,y_px` 反算回数据坐标并与
  `x,y` 比较（相对容差 1e-5），验证像素到数据坐标换算闭环。
- `figure.svg`：可解析；尺寸与 `figure_width_mm` 一致；每个系列名出现在文本中；
  每个系列颜色出现在 SVG 中；轴名/标题/实际使用的刻度标签出现在文本中；至少 1 个
  矢量图元；无 `<image>` 且无 `data:image`；至少 2 个 `<text>`。
- `figure.png`：可读、非空白、像素宽度 = `figure_width_mm/25.4*dpi`（±2px）。
- `result.validation.ok` 为真。结构错误返回退出码 1。
