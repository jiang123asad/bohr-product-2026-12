---
name: relationship-arrow-layout
description: "关系图/流程图箭头校正与版面重排：按输入的关系清单逐边核对连接对象与箭头方向，重排横版/竖版，检查文字溢出、遮挡与导出渲染。"
version: 1.1.0
license: MIT
tags:
  - scientific-figures
  - arrow-correction
  - layout-reflow
triggers:
  - 流程图/框架图/机制示意图中存在箭头连错对象、方向画反、箭头在源端、箭头样式不一致、连线穿过节点或连线交叉。
  - 需要把关系图从横版改为竖版或从竖版改为横版，并保持节点、标签与关系完整。
inputs:
  - case.json（relations/graph 节点与边清单、目标版面 layout、figure 图稿、output_contract）
  - 关系图图片（PNG/JPG）或 SVG
outputs:
  - figure.svg
  - figure.png
  - change_list.json
  - relations_check.json
  - layout_check.json
  - result.json
---

# 关系图箭头校正与版面重排

先读 `/input/case.json`、`task.md` 及其中引用的图稿与关系清单，按 `output_contract` 建验收清单：逐项抄下字段名、类型、交付路径与目标版面。**正确关系只来自输入**：不推断新的科学结论，不用猜测补连接，不删除节点、标签或关系来腾空间。工作目录 `/app/work`，结果写 `/app/output`。

## 1. 清点输入，建立逐边关系账本

- 关系清单：节点 `id/label`，边 `id/from/to/direction(forward|reverse|both)/label`，目标版面 `layout=horizontal|vertical`，画布与允许修改范围。
- 图稿类型：
  - **SVG**：`run.py` 原生解析节点框与边元素（支持属性或 `style` 中的 `marker-end/marker-start`，也按端点所连节点匹配无 id 的边）。
  - **PNG/JPG 位图**：没有可读几何，必须由 AI 先看图逐边核对，把观察写入 `/app/work/observations.json`，再用 `--observations` 传入（格式见下）。看不清的连接不要猜，留给关系清单决定。
- 逐边账本：`边 id | 要求 from→to | 要求方向 | 要求标签 | 图中端点 | 图中箭头端 | 结论`。`run.py` 会把账本写进 `relations_check.json` 的 `per_edge`（`required` / `detected_before` / `output` / `pass`）。

`observations.json` 格式（仅记录你实际看到的）：

```json
{
  "observed_edges": [
    {"edge_id": "k2", "from": "s3", "to": "s2", "arrow_at": "to", "note": "箭头指向 s2，与要求 s2→s3 相反"}
  ],
  "observed_defects": [
    {"type": "observed_edge_overlaps_node", "element": "k4", "note": "直线穿过 s2"}
  ]
}
```

`arrow_at` 取 `to`（目标端）、`from`（源端，箭头画反）、`none`（缺箭头）、`both`（双向）。脚本据此生成 `observed_*` 问题记录。

## 2. 运行主流程生成修正图

```bash
python3 -B /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output \
  [--observations /app/work/observations.json]
```

主流程固定执行：

1. **保留文字**：节点文字逐字保留（SVG 原文与清单大小写/中文/单位一致，不改写不缩写）；边标签保留原文。
2. **版面**：目标方向与现有布局不同 → 按入度分层重新排布（竖版逐层向下、横版逐层向右），节点尺寸按文字实际宽度估算；方向相同 → 保留原坐标，但把放不下文字的节点框放大（若放大后重叠则改为分层重排）。
3. **箭头与端点**：
   - 每条边从 `from` 节点边界出发，到 `to` 节点边界结束（端点误差 ≤1.5 px），方向由 `from→to` 决定；`direction=both` 时两端都有箭头，`forward` 时源端不得有箭头。
   - 同一节点同一侧有多条边时自动分槽，避免两个箭头落在同一点。
   - 每条边统一使用 `arrowhead` marker；**同时额外绘制显式三角 `<polygon class="arrowhead">`**，因为 PyMuPDF 等光栅化器会忽略 SVG marker，只有 polygon 能确保 PNG 里看得到箭头。
   - 直线穿过无关节点时改为正交绕行（上下左右外侧），从节点面垂直进入。
4. **边标签**：沿路径弧长取多个候选点，选与节点框、已放标签重叠最少的位置；只移动标签，不改文字。

## 3. 重排前后位置对照

`change_list.json` 的 `layout_before_after` 给出：`before_orientation`、`target_orientation`、`after_orientation`、`layout_applied`、`before_canvas_px`、`after_canvas_px`、`nodes_moved`，以及每个节点的 `before_box`、`before_center`、`before_origin`（`detected_from_svg` / `case_spec` / `none`）、`after_box`、`after_center`、`moved_px`、`moved`。`changes` 中的 `layout_change` 同步记录 before/after 摘要。

## 4. 文字溢出与遮挡审计

`layout_check.json` 从最终 SVG 元素坐标独立测量（不是引用绘图参数）：

| 字段 | 含义 |
|---|---|
| `per_node[].text_fits` / `text_overflow_px` | 节点文字 bbox 是否完全在节点框内，四边溢出像素 |
| `issues.text_overflow` | 文字溢出节点 |
| `issues.label_label_overlap` | 节点文字互相重叠 |
| `issues.edge_node_crossing` | 连线穿过无关节点 |
| `issues.edge_label_overlap` | 边标签压住节点或其他边标签 |
| `issues.edge_edge_crossing` | 非相邻边交叉点（记录坐标） |
| `issues.out_of_canvas` | 元素超出画布 |
| `issues.endpoint_gap` / `arrow_direction` | 端点未贴边界 / 箭头不在目标端或缺显式箭头 |
| `ok` / `crossing_free` / `counts` | 硬性遮挡是否清零 / 是否无交叉 / 各类计数 |

`ok=false` 时 `run.py` 会把 `status` 降为 `partial`，`validate.py` 退出 1；按 README 调整输入或如实报告，不得隐瞒。

## 5. output_contract 字段自检与导出渲染复核

- `result.json.output_contract` 原样复制 `case.json` 的 `output_contract`；`contract_compliance` 逐键给出 `mapping[key] = {value, source: result|artifact|unmapped}` 与 `all_filled`。契约里出现脚本不认识的字段时，必须在 `result.json` 中人工补齐该字段（值可为产物路径或说明），否则 `validate.py` 报 `contract-fields`。
- `result.render` 记录 `svg`、`svg_sha256`、`png`、`png_sha256`、`renderer`、`dpi`、`width_px/height_px`、`source_of_png="figure.svg"`。**PNG 必须由最终 SVG 渲染，不能单独画一遍**；`validate.py` 重算哈希、校验宽高比、并采样每个节点中心像素确认非空白。
- 修改说明：`change_list.json.issues` 每条含 `type/element/evidence/action/before/after`；位图目视发现以 `observed_*` 记录；`result.summary` 与 `change_records` 概述节点数、边数、问题数、方向与通过情况。

## 6. 独立校验（必须跑）

```bash
python3 -B /skills/weekly-skill/scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
```

退出码 0 才可保留 `status=ok`。退出 1 时按 `ERROR:` 逐条修：契约字段缺失或为 null、契约字段指向的文件不存在、产物 sha256 不符、节点/边数量或文字不一致、边关系或标签不符、箭头不在目标端、源端多余箭头、缺显式箭头 polygon、端点未贴边界、连线穿节点、per_edge 未全过、layout_check 未过、PNG 非由当前 SVG 渲染或节点中心空白。

## 逐条核对清单（专项检查）

1. **节点**：数量、id、文字逐字一致（含大小写、中文、单位、上下标写法）；仍是可编辑 `<text>`；`text_fits=true`。
2. **边**：逐条比对 `required(from,to,direction,label)` 与 `output`；箭头指向 `to`；`both` 两端都有箭头；`forward` 无源端箭头；端点贴边界（gap ≤1.5 px）。
3. **版面**：`orientation`、`canvas_px` 符合目标版面；节点不重叠且在画布内；连线不穿过无关节点；非相邻边交叉尽量为 0，残留交叉必须写进 `layout_check.json` 与 `uncertainty`。
4. **标签**：边标签文字一致；不压节点、不压其他边标签；节点文字无溢出。
5. **产物**：`figure.svg`、`figure.png`、`change_list.json`、`relations_check.json`、`layout_check.json`、`result.json` 齐全且 sha256 一致。
6. **修改说明**：每个修复动作有 before/after；位图目视结论落盘在 `observations.json`；未做的事不写进结果。

## 合成示例与复现命令

```bash
python3 -B /skills/weekly-skill/scripts/selftest.py
python3 -B /skills/weekly-skill/scripts/run.py --input examples/case.json --out /tmp/out
python3 -B /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
python3 -B /skills/weekly-skill/scripts/run.py --input examples/case_horizontal.json --out /tmp/out2 \
  --observations examples/observations.example.json
```

- `examples/case.json` + `diagram.xml`：3 节点 3 边，含 endpoint_miss、reversed_arrow、wrong_endpoint、edge_overlaps_node、inconsistent_arrowhead，目标竖版。
- `examples/case_horizontal.json` + `diagram_vertical.xml`：4 节点 4 边，中文长标签、arrow_at_wrong_end、reversed_arrow、endpoint_miss、edge_overlaps_node，目标横版（竖→横重排）。
- `examples/observations.example.json`：位图目视核对记录格式示例。

示例均为 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`，只含纯文本（输入 SVG 以 `.xml` 后缀存放，脚本按内容识别），不是正式 case 的答案。

## 边界与限制

- 不发现新生物机制、不判断新科学结论；关系、方向、标签完全以输入为准。
- 只支持矩形/圆角矩形节点与直线/正交折线路由；曲线仅按端点近似。
- 位图输入不做像素级修补：按关系清单重建矢量图并渲染，`uncertainty` 会注明；没有 `observations.json` 时不列举位图里看得见但无法程序测量的缺陷。
- 没有可用 SVG→PNG 渲染器（PyMuPDF / cairosvg / rsvg-convert / inkscape）时只交付 `figure.svg`，`status=partial` 并在 `missing`/`uncertainty` 说明，不得伪造 PNG。
- 极密集图（>100 节点）只保证不穿过节点、端点与箭头正确，不保证最少交叉。
- 若平台要求调用生图模型：以 `figure.png` 作为构图与箭头参考，生成后仍须按 `relations_check.json` 的 `per_edge` 逐条复核连接对象、箭头方向、节点/标签完整性；生图结果不能替代这里的确定性产物与账本。

## 依赖

Python 3.10+，标准库（ElementTree 等）。PNG 渲染按 PyMuPDF → cairosvg → rsvg-convert → inkscape 顺序尝试，至少一个可用；Pillow 可选（写入 PNG DPI 标签、节点中心像素复核，缺失时跳过并记 warning）。
