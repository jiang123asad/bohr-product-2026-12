# 输出契约：关系图箭头校正与版面重排

## 必需产物（/app/output）

| 文件 | 内容 |
|---|---|
| `figure.svg` | 修正并重排后的可编辑矢量关系图（节点 `<text>`、边 `<path>` + marker + 显式 `<polygon class="arrowhead">`） |
| `figure.png` | 由最终 `figure.svg` 渲染的预览（缺失渲染器时不伪造，状态 `partial`） |
| `change_list.json` | 问题清单、变更记录、`layout_before_after` 前后位置对照 |
| `relations_check.json` | 拓扑签名、`per_edge` 逐边箭头账本、`per_node` 文字核对、`layout_quality` 摘要 |
| `layout_check.json` | 文字溢出与遮挡审计（逐节点、逐边、issues、counts） |
| `result.json` | 统一结果契约 |

## result.json 字段

```json
{
  "case_id": "...",
  "challenge_id": "challenge-1233bebf",
  "skill_version": "1.1.0",
  "status": "ok | partial | empty | error",
  "summary": "一句话结果（节点/边/问题数、方向、账本通过数、版面审计）",
  "output_contract": { },
  "artifacts": [{"path": "figure.svg", "kind": "svg", "sha256": "...", "bytes": 0}],
  "sources": [{"path": "...", "sha256": "...", "kind": "case|diagram", "status": "ok"}],
  "evidence": [ ],
  "uncertainty": [ ],
  "missing": [ ],
  "change_records": [ ],
  "change_list": { "detected_issues": 0, "emitted_changes": 0, "nodes": 0, "edges": 0,
                   "layout_applied": true, "nodes_moved": 0 },
  "topology_check": { "node_labels_preserved": true, "edge_topology_preserved": true,
                      "edges_all_pass": true, "cycles": false },
  "layout_check": { "ok": true, "crossing_free": true, "counts": { }, "artifact": "layout_check.json" },
  "render": { "svg": "figure.svg", "svg_sha256": "...", "png": "figure.png", "png_sha256": "...",
              "renderer": "PyMuPDF", "dpi": 200, "width_px": 1084, "height_px": 788,
              "source_of_png": "figure.svg" },
  "visual_observations": { "source": "...", "observed_edges": 0, "observed_defects": 0, "derived_issues": 0 },
  "contract_compliance": { "present": true, "filled": [ ], "unmapped": [ ], "all_filled": true,
                           "mapping": { "figure_svg": {"value": "figure.svg", "source": "artifact"} } },
  "validation": { "ok": true, "errors": [], "warnings": [], "checks": [ ] }
}
```

`visual_observations` 仅在提供 `observations.json`（或 `--observations`）时出现。

## relations_check.json 逐边账本

```json
{
  "topology_preserved": true,
  "per_edge": [{
    "id": "e1",
    "required": {"from": "n1", "to": "n2", "direction": "forward", "label": "raw"},
    "detected_before": {"from": "n1", "to": "n2", "marker_end": "url(#m1)", "marker_start": null,
                        "start_gap_px": 0.0, "end_gap_px": 31.62, "issue_types": ["endpoint_miss"]},
    "output": {"from": "n1", "to": "n2", "direction": "forward",
               "start_point": [260.0, 83.0], "end_point": [260.0, 167.0],
               "start_gap_px": 1.0, "end_gap_px": 1.0, "start_on_from": true, "end_on_to": true,
               "marker_end": "url(#arrowhead)", "marker_start": null,
               "arrow_at_to": true, "arrowhead_shapes": 1, "label": "raw"},
    "pass": true
  }],
  "per_node": [{"id": "n1", "label": "Input", "expected_label": "Input", "label_matches": true,
                "text_fits": true, "text_overflow_px": {"left": 0, "right": 0, "top": 0, "bottom": 0},
                "box": [205.0, 40.0, 315.0, 84.0]}],
  "edges_all_pass": true,
  "edges_passing": 3,
  "layout_quality": {"ok": true, "crossing_free": true, "counts": { }, "issues": { }}
}
```

## layout_check.json

- `ok`：无文字溢出、节点文字重叠、边穿无关节点、边标签遮挡、越界、端点 gap、箭头方向问题。
- `crossing_free`：无非相邻边交叉；交叉点列在 `issues.edge_edge_crossing` 并写入 `uncertainty`。
- `per_node[].text_fits` / `text_overflow_px`：文字 bbox 四边溢出像素（>0.5 px 即不合格）。
- `layout_before_after`：与 `change_list.json` 相同的节点前后坐标对照。

## 状态语义

- `ok`：核心产物齐全，独立校验通过（`validation.ok=true`），`layout_check.ok=true`，无未解决项。
- `partial`：产物存在但有未解决项或降级（无渲染器、位图无观察记录、残留交叉、契约字段缺失等），必须在 `uncertainty`/`missing`/`validation` 说明。
- `empty`：没有可用输入图稿；不生成假图。
- `error`：输入不可读或结构错误；尽量写 `result.json`，`validate.py` 退出 1。

## 契约处理

- `case.json` 的 `output_contract` **原样复制**到 `result.json.output_contract`。
- 逐键映射：`required_fields`/`fields`/`properties`/`required` 列出的键并入检查；规则键本身不当作输出字段。
- 能识别的键：result 已有同名键直接填；否则按后缀（svg/png/image/figure/diagram/pdf…）或关键词（change/note/modif→`change_list.json`、relations/check/ledger→`relations_check.json`、layout→`layout_check.json`）映射到产物路径。
- 不能识别的键写 `null` 并列进 `contract_compliance.unmapped`，由 AI 在 `result.json` 中人工补齐；`validate.py` 对任何缺失/null 契约键报 `contract-fields` 错误。
- 不擅自改契约键名，不把未产出的文件写进 `artifacts`。

## 校验（validate.py）

检查：result 结构、case_id、status 枚举、契约原样与逐键字段自检、契约字段指向的文件存在、产物存在与 sha256、问题字段完整性、`layout_before_after` 覆盖所有节点、`relations_check` 账本（边数/节点数/每条 pass/文字贴合）、`layout_check` 审计通过、SVG 节点/边数量、可编辑 `<text>`、边关系与标签与拓扑一致、marker 与显式 polygon 箭头、源端无多余箭头、端点 gap ≤1.5 px、路径不反向、不穿无关节点、`result.render` 的 SVG/PNG sha256 与 `source_of_png`、PNG 可读非空白/宽高比/节点中心像素非空白、`result.validation.ok`。结构错误退出码 1。
