# 好任务

面向科研论文流程图、框架图、机制示意图的“箭头校正 + 版面重排”：输入是已有关系图（PNG/JPG 图片或 SVG）、正确的节点与关系清单（含 from→to、方向、边标签）、目标版面（横版/竖版）和 output_contract；期望产出是修正后的图稿（可编辑 SVG + 由 SVG 渲染的 PNG）、逐条修改说明，以及满足契约的 result.json。

典型错误：箭头连到错误节点、方向画反、箭头画在源端、箭头样式不一致、连线穿过无关节点、横竖版切换后文字溢出或标签遮挡。任务价值在于把“关系正确、版面清楚、可复核”变成可执行的流程：每条边的连接对象与箭头方向有账本，重排前后有坐标对照，文字溢出与遮挡有独立审计，而不是只凭观感重画一张图。

明确不处理：不发现新的生物机制或科学结论，关系与方向完全以输入为准；不靠删除节点、标签或关系腾空间；不做位图像素级修补（位图输入按关系清单重建矢量图）；不处理手绘图标、自由曲线美术字等非节点-连线结构。

# 好作品

- **入口与分工**：`SKILL.md` 给出编号步骤与专项核对清单；`scripts/run.py` 负责检测→修复→重排→审计→出图；`scripts/figurekit.py` 提供 SVG 解析、几何、渲染与契约工具；`scripts/validate.py` 独立复核并以退出码 1 报告结构错误；`scripts/selftest.py` 跑合成端到端自测；`references/` 记录方法、输出契约与失败模式；`examples/` 是两个纯文本合成样例与位图目视记录格式。
- **逐边箭头账本**：`relations_check.json.per_edge` 记录要求 `from/to/direction/label`、修复前检测到的端点与 marker（含 gap）、输出端点/箭头端/显式箭头数及 `pass`；`per_node` 记录文字一致性与 `text_fits`。SVG 输入原生解析（支持 `style` 中的 marker、无 id 边按端点匹配），位图输入用 `observations.json` 把 AI 目视核对落盘为 `observed_*` 问题。
- **重排前后对照**：`change_list.json.layout_before_after` 给出前后方向、画布、每节点 before/after 框与中心、位移像素与来源（SVG 检测框或 case 规格）。
- **文字溢出与遮挡审计**：`layout_check.json` 从最终 SVG 独立测量文字溢出、节点文字重叠、边穿无关节点、边标签压节点/互压、边间交叉、越界、端点 gap、箭头方向；`ok=false` 时状态降为 `partial`。
- **导出渲染复核**：SVG 同时写 marker 与显式三角 `<polygon class="arrowhead">`（PyMuPDF 等光栅化器忽略 SVG marker，否则 PNG 中无箭头）；PNG 只由最终 SVG 渲染，`result.render` 记录两边 sha256、渲染器与 DPI，`validate.py` 重算哈希并采样节点中心像素确认非空白。
- **契约字段自检**：`output_contract` 原样复制；`contract_compliance.mapping` 逐键标注来源（result/artifact/unmapped）与 `all_filled`；`validate.py` 检查每个契约键非空且指向的文件存在。
- **版面修正**：同侧多边锚点分槽、被遮挡边正交绕行并从节点面垂直进入、边标签候选点避让；保留原布局时放大放不下文字的节点框，若重叠则改走分层重排。

# 好效果

以下均为本包 `examples/` 合成样例的本地实际运行结果（`python3 scripts/selftest.py`），不代表官方案例分数。

- 例 1（`case.json` + `diagram.xml`，输入 SVG 文本，横→竖，3 节点 3 边）：检出 endpoint_miss、reversed_arrow、wrong_endpoint、edge_overlaps_node、inconsistent_arrowhead 共 8 条问题；3 节点全部重排；`edges_passing=3/3`，`layout_check.ok=true`，`validate.py` 退出 0。
- 例 2（`case_horizontal.json` + `diagram_vertical.xml`，输入 SVG 文本，竖→横，4 节点 4 边，含中文标签“核酸提取与质控”与长边）：检出 arrow_at_wrong_end、reversed_arrow、endpoint_miss、edge_overlaps_node、inconsistent_arrowhead 共 7 条问题；4 节点全部重排；`edges_passing=4/4`，所有节点 `text_fits=true`，PNG 中中文标签与 4 个箭头可见，`validate.py` 退出 0。
- 观察记录合并：`observations.example.json` 产生 observed_reversed_arrow、observed_arrow_at_wrong_end、observed_edge_overlaps_node，状态 ok，`validate.py` 退出 0。
- 位图输入：用例 2 渲染的 PNG 作为输入重建，`status=ok`，`validate.py` 退出 0。
- 边界与负向：契约字段指向不存在文件时 `validate.py` 退出 1；缺少关系清单时 `status=partial` 且不生成假图；另有双向边+环、任意 id/`style` marker、保留原布局并放大节点等合成用例手工跑通。

仍会失败或受限：位图只做按清单的矢量重建，不保留原图美术风格；无可用 SVG→PNG 渲染器时只能交付 SVG 并标 `partial`；极密集图只保证不穿节点与箭头正确，不保证最少交叉；未运行任何官方评分或评测。
