# 输出契约：G04 中英文混排与字体排版

## 必需产物

| 文件 | 内容 |
|---|---|
| `figure.svg` | 修正后的可编辑图；位图输入时为嵌入修正位图的包装 SVG |
| `figure.png` | 由最终 `figure.svg` 渲染的预览，带 DPI 元数据 |
| `labels.json` | 逐条文本修订、字体栈、行布局、bbox、符号清单与保真记录 |
| `font_report.json` | 请求/实际字体、字体栈、覆盖与缺失码点 |
| `result.json` | 统一结果契约（见下） |

## result.json 最小字段

```json
{
  "case_id": "...",
  "challenge_id": "challenge-f2630d48",
  "skill_version": "1.1.0",
  "status": "ok | partial | empty | error",
  "language": "zh | en | bilingual",
  "summary": "一句话结果",
  "output_contract": {},
  "artifacts": [{"path": "figure.svg", "kind": "svg", "sha256": "...", "bytes": 0}],
  "sources": [{"path": "...", "sha256": "...", "kind": "figure", "status": "ok"}],
  "label_audit": {"applied": 0, "total": 0, "not_found": 0, "skipped": 0,
                  "layout_failed": 0, "overflow": 0, "fidelity_failed": 0},
  "issues_summary": {},
  "preservation": {"non_text_preserved": true, "non_target_text_preserved": true},
  "render": {"renderer": "PyMuPDF", "dpi": 300, "source": "figure.svg", "target": "figure.png"},
  "change_records": [],
  "uncertainty": [],
  "missing": [],
  "validation": {"ok": true, "errors": [], "warnings": [], "checks": []},
  "contract_compliance": {"present": true, "filled": [], "unmapped": [],
                          "required_files": [], "missing_required_files": [], "ok": true}
}
```

`issues_summary` 包含 `total`、`applied`、`not_found`、`skipped`、`layout_failed`、`overflow`、`fidelity_failed`、`bilingual_incomplete`、`language_cleanup`、`not_found_ids`。

## labels.json 每条记录

`index`、`id`、`match`、`old`/`before`、`after`、`status`、`language`、`font_family`、`font_families`、`font_stack`、`font_note`、`coverage_known`、`missing_chars`、`unverified_chars`、`requested_missing`、`lines`、`line_sizes`、`line_roles`、`font_size_pt`、`secondary_size_pt`、`max_width`、`max_width_source`、`container`、`bounds`、`bbox`、`block_height`、`wrap_count`、`moved_y`、`moved_x`（如有）、`overflow_x`、`overflow_y`、`fit_shrinks`、`text_fidelity`、`symbols_before`、`symbols_after`、`symbols_preserved`。位图记录另含 `background`、`foreground`、`fidelity_method`。

## 状态语义

- `ok`：核心产物齐全，所有修订应用，独立校验通过，无未解决项。
- `partial`：核心产物存在，但有缺字/覆盖未知、语言清理、溢出/重叠、未匹配、位图近似或渲染降级；必须在 `uncertainty` 说明。
- `empty`：没有可用图稿或没有适用的修订项；不生成假图。
- `error`：`case.json` 不可读、缺渲染所必需的位图依赖或输入结构错误；写可写的 `result.json` 并退出 1。

## 契约处理

- `case.json` 的 `output_contract` 原样复制到 `result.json`，不删键、不改名。
- `contract_requirements` 识别：
  - 直接字段名（如 `figure_svg`、`figure_png`、`labels`、`font_report`、`summary`）；
  - `required_fields`/`fields`/`properties`/`required` 中的字段名；
  - `required_files`/`required_outputs`/`files`/`outputs`/`artifacts` 中的文件名；
  - 契约对象里以常见文件后缀结尾的直接键。
- `contract_compliance` 把字段映射到真实结果字段或产物路径；无法映射的字段保留 `null` 并列入 `unmapped`，缺少必需文件列入 `missing_required_files`；`ok` 仅在两者均为空时为真。
- 不把未产出的文件写进 `artifacts`；`artifacts` 的 sha256/bytes 在写文件后计算，`validate.py` 重新核对。

## 校验

`validate.py` 检查：结果与契约、字段非空、必需文件、产物路径与 sha256/bytes、核心产物齐全、修订状态、字体族/覆盖、`text_fidelity`、overflow、双语字号比、目标精确文本与符号清单、画布/容器 containment、目标文本重叠、字体报告、非文本属性与几何、非目标文本、PNG 可读/非空/宽高比/DPI，以及最终 SVG 重渲染与 `figure.png` 的像素比对。结构或保真错误退出码 1。
