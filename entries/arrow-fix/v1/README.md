# G02 关系图箭头校正与版面重排

面向流程图、框架图、机制示意图：按输入的关系清单逐边核对连接对象与箭头方向，把横版改成竖版（或反之），并给出可复核的前后对照、文字溢出与遮挡审计。

## 目录

```text
.
├── SKILL.md
├── SUBMISSION.md
├── README.md
├── references/
│   ├── method.md            # 判定规则与算法
│   ├── output-contract.md   # 产物与 result.json 字段
│   └── failure-modes.md     # 失败模式与处理
├── scripts/
│   ├── figurekit.py         # 共享 SVG 解析/几何/渲染/契约工具
│   ├── run.py               # 主流程：检测→修复→重排→审计→出图
│   ├── validate.py          # 独立校验（结构/箭头/版面/渲染，错误退出 1）
│   └── selftest.py          # 合成端到端自测
└── examples/                # 合成输入（纯文本）
    ├── case.json            # 例 1：横→竖，3 节点 3 边
    ├── diagram.xml           # 输入 SVG 文本（用 .xml 后缀以符合纯文本包约束）
    ├── case_horizontal.json # 例 2：竖→横，4 节点 4 边，中文长标签
    ├── diagram_vertical.xml  # 输入 SVG 文本（.xml 后缀）
    └── observations.example.json  # 位图目视核对记录格式
```

## 快速开始

```bash
python3 -B scripts/run.py --input examples/case.json --out /tmp/out
python3 -B scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
python3 -B scripts/run.py --input examples/case_horizontal.json --out /tmp/out2 --observations examples/observations.example.json
python3 -B scripts/selftest.py
```

平台调用（Skill 挂载在 `/skills/weekly-skill`）：

```bash
python3 -B /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output \
  [--observations /app/work/observations.json]
python3 -B /skills/weekly-skill/scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
```

## 输入约定

- `case.json`：`relations`/`graph` 下的 `nodes`（`id`, `label`，可选 `x/y/w/h/bbox`）与 `edges`（`id`, `from`, `to`, 可选 `label`, `direction=forward|reverse|both`）；`figure`/`diagram`/`image` 指向 SVG 或位图；`layout`/`orientation` 为目标版面（缺省时保持现有方向的判定结果）；`canvas` 可选；`output_contract` 原样保留。
- 边/节点的键名兼容 `source/target/tail/head`、`name/title/text`、`vertices/links/arrows` 等别名。
- 位图输入可附 `observations.json`（`--observations` 或 case 的 `observations` 字段）：`observed_edges[{edge_id, from, to, arrow_at, note}]` 与 `observed_defects[{type, element, note}]`，转换成 `observed_*` 问题记录写入 `change_list.json`。

## 输出

| 文件 | 内容 |
|---|---|
| `figure.svg` | 可编辑矢量图（节点 `<text>`、边 `<path>` + marker + 显式 `<polygon class="arrowhead">`） |
| `figure.png` | 由最终 `figure.svg` 渲染的预览 |
| `change_list.json` | 问题清单 + 变更记录 + `layout_before_after` 前后位置对照 |
| `relations_check.json` | 拓扑校验 + `per_edge` 逐边箭头账本 + `per_node` 文字核对 + `layout_quality` 摘要 |
| `layout_check.json` | 逐节点文字溢出、标签/连线/边间遮挡审计 |
| `result.json` | 统一结果契约（含 `output_contract`、`contract_compliance`、`render`、`artifacts` 哈希） |

## 自测结果（合成样例，非官方分数）

```text
python3 -B scripts/selftest.py
SELF-TEST PASS (2 synthetic SVG cases + observations merge + raster input + negative contract + analysis-only)
```

- 例 1：3 节点 3 边，检出 endpoint_miss / reversed_arrow / wrong_endpoint / edge_overlaps_node / inconsistent_arrowhead；横→竖全部 3 节点重排；`edges_passing=3/3`，`layout_check.ok=true`，validate 退出 0。
- 例 2：4 节点 4 边（中文标签“核酸提取与质控”等），检出 arrow_at_wrong_end / reversed_arrow / endpoint_miss / edge_overlaps_node / inconsistent_arrowhead；竖→横 4 节点重排；`edges_passing=4/4`，`text_fits` 全为真，PNG 中箭头与中文可见，validate 退出 0。
- 观察记录合并：`observations.example.json` 生成 observed_reversed_arrow / observed_arrow_at_wrong_end / observed_edge_overlaps_node，validate 退出 0。
- 位图输入：由例 2 渲染 PNG 作为输入重建，status=ok，validate 退出 0。
- 负向：契约字段指向不存在的文件 → validate 退出 1；缺少关系清单 → status=partial 且不生成假图。

## 实现要点

- **箭头双保险**：SVG `marker-end` 保留语义，同时画显式三角形 `<polygon>`；PyMuPDF/MuPDF 不渲染 SVG marker，没有 polygon 时 PNG 里看不到箭头。
- **锚点分槽**：同一节点同一侧多条边按槽位分散锚点，避免箭头重合；被遮挡的边改为节点中心间正交路由后裁剪到边界，从节点面垂直进入。
- **文字适配**：自动布局按 `text_metrics` 估宽；保留原布局时若节点框放不下文字则扩大节点，扩大后重叠则改走分层重排；仍放不下则按字号下限收缩并在审计中报溢出。
- **独立审计**：`audit_output` 与 `validate.py` 均从最终 SVG 元素坐标重新测量，不信任绘图参数。

## 依赖

Python 3.10+，标准库。PNG 渲染按 PyMuPDF → cairosvg → rsvg-convert → inkscape 顺序尝试（至少一个可用）；Pillow 可选（PNG DPI 标签、节点中心像素复核）。无任何渲染器时只交付 `figure.svg`，`status=partial` 并在 `missing`/`uncertainty` 说明。

## 说明

- 合成示例只用于自测，不是官方 case 的答案；不要据此声称官方分数。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；预览在运行/自测时从 SVG 生成。
- 未运行任何官方评分或评测。
