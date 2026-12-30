# 方法说明：关系图箭头校正与版面重排

## 目标

在保持输入给出的节点、边、方向与标签不变的前提下，修正连错对象、方向画反、箭头在源端、样式不一致、连线穿节点等问题，并把关系图重排到目标版面（横版/竖版）。

## 输入与归一化

- `case.json` 的 `relations`/`graph` 中的 `nodes`（id、label、可选 x/y/w/h/bbox、shape）与 `edges`（id、from、to、label、direction=forward|reverse|both）；兼容 `source/target/tail/head`、`vertices/relations/links/arrows` 等别名，也支持节点用 label 代替 id。
- 图稿：`figure`/`diagram`/`image`/`svg` 字段或输入目录内第一个 `.svg/.png/.jpg`。SVG 原生解析；位图通过 `--observations`（或 `observations` 字段）纳入目视核对记录。
- 拓扑签名：节点 id 集合 + 有向边集合（from,to,direction）+ 标签集合；修复前后必须完全一致。

## 算法

### 1. 原生检测（SVG）

- 节点框：先按 `id` / `node-<id>`，再按与标签文字匹配、包含该文字的最小 `<rect>`。
- 边元素：`line/path/polyline` 且带 `marker-end` 或 `marker-start`（属性或 `style` 均可）；先按 id / `edge-<id>` 匹配，若无 id 匹配则按端点所落节点对（正序或反序）从未占用的边元素中择优。
- 逐边判定：
  - `endpoint_miss`：端点到最近节点框的距离 >2.5 px；
  - `reversed_arrow`：起始端最近节点 = 要求 `to` 且末端最近节点 = 要求 `from`；
  - `wrong_endpoint`：检测到的节点对与要求不符且不是单纯反向；
  - `arrow_at_wrong_end`：forward 边只有 `marker-start` 没有 `marker-end`；
  - `missing_arrowhead`：两端都没有 marker；`inconsistent_direction`：forward 边两端都有箭头；
  - `missing_arrowtail`：both 边缺 `marker-start`；`inconsistent_arrowhead`：marker 不是统一的 `arrowhead`；
  - `edge_overlaps_node`：路径各线段（Liang–Barsky 裁剪）穿过无关节点框（pad=1 px）。

### 2. 版面

- 目标方向与现有布局不同：按拓扑入度分层（Kahn，环上节点按输入顺序追加并记录 `cyclic_nodes`），竖版逐层向下、横版逐层向右；节点尺寸按 `text_metrics` 估宽（CJK 1.0 em、窄字符 0.28 em、其余 0.56 em），宽 = max(110, 文字宽+28)，高 42（>28 字符 58）；层间 86 px、同层 26 px、边距 40 px，画布不小于 520×360。
- 目标方向与现有布局相同：保留 case/SVG 给出的坐标；若节点框放不下文字，按 11 px 字号把框绕中心放大，再把整体平移到画布内；放大后节点重叠则改走分层重排。
- case 未给 layout 时，由现有节点坐标的主轴判定方向并保持。

### 3. 锚点、路由与箭头

- 每条边按两节点中心的相对位置选主导面（left/right/top/bottom）；同一节点同一面有多条边时按边顺序在面上分槽（-0.3…+0.3），避免箭头重合。
- 锚点落在节点边界外 1 px（pad=1）。若两槽锚点连线与无关节点相交（pad=2 px），改为在两节点中心之间做正交路由（先试 L/Z，再试障碍并集外侧四向绕行，gap=24 px），再裁剪到两节点边界（按接近方向垂直进入节点面）。
- 箭头：forward 只在 `to` 端，both 两端都有；每条边写 `marker-end="url(#arrowhead)"`（both 另加 `marker-start="url(#arrowtail)"`），**并额外绘制显式三角 `<polygon class="arrowhead">`**（长 10 px、半宽 4.5 px，尖端在路径端点）。原因是 PyMuPDF/MuPDF 等光栅化器不渲染 SVG marker，没有 polygon 时 PNG 中看不到箭头。
- 边标签：沿路径弧长取 0.5/0.35/0.65/0.22/0.78 五个候选点，按与节点框、已放边标签的重叠面积与越界情况打分，取最低者；只移动标签，不改文字。

### 4. 独立审计（从最终 SVG 重新测量）

`audit_output` 读取最终 SVG 的元素坐标，输出 `layout_check.json` 与 `relations_check.json.per_edge`：

- 节点：文字 bbox 是否在节点框内（`text_fits`、四边溢出像素）、节点文字两两重叠；
- 边：起点贴近 from 框、终点贴近 to 框（gap ≤1.5 px）、marker 与 polygon 数量、末端是否更接近源节点（反向）、路径是否穿无关节点、边标签是否压节点/其他边标签、边间交叉点（排除节点 1.5 px 邻域）；
- 画布：节点与路径是否越界。

硬性项（文字溢出、标签重叠、边穿节点、边标签遮挡、越界、端点 gap、箭头方向）任一非零则 `ok=false`，`run.py` 把状态降为 `partial`；边间交叉只计 `crossing_free` 与警告，并在 `uncertainty` 说明。

### 5. 变更记录

- `change_list.json.issues`：检测到的每个问题（`issue_id/type/element/evidence/action/before/after`，位图目视为 `observed_*`）。
- `change_list.json.layout_before_after`：前后方向与画布、每节点 before/after 框与中心、位移像素、来源。
- `relations_check.json`：拓扑签名、`per_edge` 账本、`per_node` 文字核对、`layout_quality` 摘要。

## 不确定度

- 文字宽度按字符类别估算（未量测真实字体度量），估宽误差约 ±10%；审计以同一估算口径检查，真实渲染如略有差异需目视复核。
- 缺少关系清单时不猜关系（`partial`）；位图未提供 `observations.json` 时不列举无法程序测量的缺陷；无渲染器时只交付 SVG。
- 缺失数据、缺失渲染器、残留边交叉均进入 `uncertainty`/`missing`，不静默通过。

## 可复现性

- 不使用随机数；同输入同输出（时间戳与绝对路径除外）。
- 输出 SVG 文本保持可编辑 `<text>`；PNG 只从最终 SVG 渲染；`result.render` 记录 SVG/PNG 的 sha256 与渲染器、DPI。
- `result.json` 记录 `skill_version`、源文件 sha256、产物 sha256、验证摘要与 `contract_compliance`。
