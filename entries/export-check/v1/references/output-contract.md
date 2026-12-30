# 输出契约：S06 科研绘图规范导出与文件检查

## 必需产物

| 文件 | 内容 |
|---|---|
| `<file_name>` | 目标格式的图文件：TIFF/PDF/EPS 之一，单页，文件名与 `要求.json.file_name` 完全一致 |
| `preflight.json` | 基于真实导出文件逐项实测的预检报告 |
| `result.json` | 平台统一结果契约 + `output_contract` 原样保留 + 复核与自检证据 |

评测入口：`python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`。

## preflight.json 精确结构

```json
{
  "file": "Fig2.pdf",
  "checks": {
    "format":            {"required": "PDF",    "measured": "PDF",     "pass": true},
    "width_mm":          {"required": 89,       "measured": 88.98,     "pass": true},
    "height_mm":         {"required": "<= 240", "measured": 66.7,      "pass": true},
    "fonts":             {"required": "embed",  "measured": "TrueType","pass": true},
    "min_line_width_pt": {"required": ">= 0.5", "measured": 0.6,       "pass": true},
    "transparency":      {"required": "none",   "measured": "none",    "pass": true},
    "file_size_mb":      {"required": "<= 5",   "measured": 0.041,     "pass": true}
  },
  "all_pass": true
}
```

- 顶层固定 `file`、`checks`、`all_pass`；`file` 为 `file_name`；`all_pass` 为布尔值且严格等于 `checks` 中所有 `pass` 的与运算。
- 每个检查对象含 `required`、`measured`、布尔 `pass`。
- 必填 `checks` 键：
  - 所有格式：`format`、`width_mm`、`height_mm`、`file_size_mb`
  - `format=="TIFF"`：`dpi`、`color_mode`；`compression=="LZW"` 时加 `compression`
  - `format` 为 `PDF`/`EPS`：`fonts`、`min_line_width_pt`；文件内含位图时加 `dpi`
  - `transparency_allowed==false`：`transparency`
- 本包附加检查：`page_count`（PDF/EPS）、`pixel_size`（TIFF）、`vector_content`（PDF/EPS），同样遵守 required/measured/pass 结构并参与 `all_pass`。
- `measured` 单位：`width_mm`/`height_mm` 为 mm 数值；`dpi` 为数值；`min_line_width_pt` 为 pt 数值；`file_size_mb` 为 `字节/1048576` 数值；`color_mode` 为 `RGB`/`CMYK`/`Grayscale`。
- `fonts` measured：PDF embed 为 `TrueType`/`Type1` 等实际类型（不得是 Type3）；PDF outline 为 `outline`；EPS embed 为 `Type42`/`Type1`；EPS outline 为 `outline`；无文字时为 `no text`。
- `transparency` measured：`none` 或发现的透明度来源（如 `ExtGState alpha 0.5`、`SMask`）。

## result.json 最小字段

```json
{
  "case_id": "...",
  "challenge_id": "challenge-aa714625",
  "skill_version": "2.0.0",
  "status": "ok | partial | empty | error",
  "summary": "一句话结果",
  "output_contract": { "...12 个输入字段原样..." },
  "requirements": { "规范化后的要求值": "..." },
  "artifacts": [{"path": "Fig2.pdf", "kind": "pdf", "bytes": 1234, "sha256": "..."}],
  "sources": [{"path": "...", "role": "requirements|figure_source", "bytes": 0, "sha256": "..."}],
  "issues_summary": {"checks": 0, "pass": 0, "fail": 0, "failed_checks": []},
  "preflight_checks": {"format": {"required": "...", "measured": "...", "pass": true}},
  "preflight_details": { "字体/文字/线宽/位图/透明实测细节": "..." },
  "reopen_readers": ["PyMuPDF", "pypdf"],
  "contract_selfcheck": {
    "required_fields": {"journal": {"present": true, "type": "str"}},
    "all_fields_present": true,
    "output_contract_verbatim": true,
    "file_name_matches": true,
    "required_check_keys": [],
    "present_check_keys": [],
    "missing_required_checks": [],
    "all_pass_matches_checks": true
  },
  "uncertainty": [],
  "missing": [],
  "change_records": [],
  "validation": {"ok": true, "errors": [], "warnings": []}
}
```

## 状态语义

- `ok`：目标文件存在，preflight 全部检查通过，无错误。
- `partial`：目标文件存在，但有检查未通过（例如文件超过大小上限）；失败项写入 `uncertainty` 与 `validation.errors`。
- `empty`：没有可用输入；不生成假图（保留兼容语义）。
- `error`：要求 JSON 不可读、脚本缺 `make_figure()`、返回非 Figure 或导出异常；尽量写 `result.json` 与空 checks 的 `preflight.json`，退出码 1。

## 契约处理

- 输入要求 JSON 原样复制到 `result.json.output_contract`，不改键名、不丢字段。
- 能识别的键写入 `requirements` 规范化字段；未知键仍保留在 `output_contract`。
- 不把未产出的文件写进 `artifacts`；每个 artifact 的 sha256/bytes 与磁盘一致。
- `contract_selfcheck` 检查 12 字段齐全、`file_name` 一致、必填检查键齐全、`all_pass` 与逐项结果一致。

## 复核

- TIFF：Pillow `open`+`load` 读取 mode/dpi/compression 标签/像素/alpha。
- PDF：PyMuPDF 打开并读取页数、页面尺寸、字体嵌入与 Type、文字、位图有效 DPI、描边线宽、透明度对象；pypdf 二次打开核对页数与文字。
- EPS：latin-1 解析头、BoundingBox、FontType、文本操作、setlinewidth、图像 DPI、alpha 操作符。
- 所有测量值写入 `preflight.json` 与 `result.json.preflight_details`；失败不写成通过。
