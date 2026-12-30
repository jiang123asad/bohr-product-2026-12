# 失败模式：关系图箭头校正与版面重排

## 检测与处理

| 失败 | 检测方式 | 行为 |
|---|---|---|
| 箭头未贴节点边界 | 端点到最近节点框距离 >2.5 px（检测）/ 输出端点 gap >1.5 px（审计） | 按锚点重算边界交点；不通过则 `partial` |
| 箭头方向反了 | 起始端最近节点 = 要求 to 且末端最近节点 = 要求 from（SVG 几何） | 按 `from→to` 重画路径与箭头 |
| 箭头画在源端 | forward 边只有 `marker-start` 无 `marker-end` | 在 `to` 端画箭头并去掉源端箭头 |
| 箭头缺失/多画 | 两端无 marker / forward 边两端都有 marker / both 边缺 marker-start | 按 direction 统一为单端或双端 |
| 箭头样式不一致 | `marker-end` 不含 `arrowhead` | 统一为 `arrowhead`（both 另加 `arrowtail`） |
| PNG 里看不到箭头 | PyMuPDF/MuPDF 忽略 SVG marker；审计要求 `polygon.arrowhead` 数量 ≥1（both ≥2） | 每条边额外画显式三角 polygon |
| 箭头落在同一点 | 同节点同面多条边共用锚点 | 锚点分槽（-0.3…+0.3） |
| 连线穿过无关节点 | 路径线段 Liang–Barsky 与无关节点框相交（pad=1/2 px） | 两节点中心间正交绕行后裁剪到边界，垂直进入节点面 |
| 边与边交叉 | 线段真交点（排除节点 1.5 px 邻域） | 记入 `edge_edge_crossing` 与 `uncertainty`，不谎称无交叉 |
| 文字溢出节点 | 文字 bbox 超出节点框 >0.5 px | 自动布局按文字估宽；保留布局时放大节点；仍不够则按 7 px 下限缩字并记 `text_overflow` |
| 标签压住节点/标签 | 边标签背景框与节点框/其他边标签重叠面积 >1 px² | 沿路径候选点避让；仍重叠记 `edge_label_overlap` |
| 节点文字重叠 | 节点文字 bbox 两两重叠 | 改走分层重排；仍重叠记 `label_label_overlap` |
| 元素越出画布 | 节点框/路径坐标超出 viewBox | 平移到画布内；仍越界记 `out_of_canvas` |
| 契约字段缺失 | `contract_compliance.unmapped` / `validate.py` `contract-fields` | 写 null 并标 unmapped，由 AI 补齐；validate 退出 1 |
| PNG 与 SVG 不同步 | `result.render.svg_sha256/png_sha256` 重算不符 | validate 报 `render-svg-hash`/`render-png-hash` |
| PNG 空白 | 非白像素比例 <0.005 或节点中心像素为白 | validate 报 `png-nonblank`/`png-node-ink` |
| 边元素 id 与清单不同 | 按端点所落节点对匹配未占用的 marker 元素 | 仍匹配不上记 `edge_not_found`，按清单重建该边 |
| 位图输入无几何 | 输入非 SVG | 按关系清单矢量重建；有 `observations.json` 则合并 `observed_*`，无则记 `uncertainty` |
| 无渲染器 | PyMuPDF/cairosvg/rsvg-convert/inkscape 全不可用 | 只交付 SVG，status=partial，missing 写 `figure.png`，不伪造 |

## 通用原则

1. **先检测，再修复**：检测不到的差异不进入修复逻辑。
2. **只修允许修的层**：几何/布局/标签位置可改；节点文字、边文字、from→to 语义与标签内容不得改写。
3. **修不了就标记**：`flagged`/`missing`/`uncertainty`/`layout_check.issues` 必须出现在产物中，不能静默通过。
4. **不伪造**：不补数据、不造文本、不把 SVG 没渲染成 PNG 说成已渲染、不把估算说成精确值。
5. **结构错误退出 1**：`validate.py` 对缺失产物、哈希不符、契约被改/缺字段、箭头/端点/版面不变量破坏返回非零。

## 本任务的已知边界

只支持矩形/圆角矩形节点；路由以直线与正交折线为主，曲线按端点近似；位图不做像素级修补；极密集图（>100 节点）只保证不穿过节点、端点与箭头正确，不保证最少交叉；若调用生图模型，其输出不替代本流程的确定性产物与账本，须按 `per_edge` 复核。
