# 输出契约：G01 系列图版式与风格统一

## 必需产物

| 文件 | 内容 |
|---|---|
| `figures/<name>.svg` | 统一后的可编辑矢量图（多图）；单图另有 `figure.svg` 别名 |
| `figures/<name>.png` | 从最终 SVG 重渲染的位图；单图另有 `figure.png` 别名 |
| `style.json` | 生效的样式规范、颜色映射与复用规则 |
| `style_report.json` | 逐元素变更记录、角色判定、逐图证据与一致性汇总 |
| `issues.json` | 已修复问题（`fixed`）与异常（`anomalies`）分列 |
| `result.json` | 统一结果契约（见下） |

## result.json 最小字段

```json
{
  "case_id": "...",
  "challenge_id": "challenge-c6011c12",
  "skill_version": "1.1.0",
  "status": "ok | partial | empty | error",
  "summary": "一句话结果",
  "output_contract": { },
  "artifacts": [{"path": "figures/panel_a.svg", "sha256": "...", "kind": "svg"}],
  "sources": [{"path": "...", "sha256": "...", "kind": "svg", "status": "ok"}],
  "evidence": [{"claim": "...", "source": "...", "locator": "...", "checks": []}],
  "issues": [{"id": "ISS-001", "figure": "...", "category": "font", "status": "fixed", "count": 8, "fix": "..."}],
  "anomalies": [{"figure": "...", "category": "data", "severity": "warning", "status": "flagged", "detail": "..."}],
  "consistency": { },
  "uncertainty": [ ],
  "missing": [ ],
  "change_records": [ ],
  "contract_compliance": {"present": true, "ok": true, "filled": [], "unmapped": [], "type_checks": []},
  "validation": {"ok": true, "errors": [], "warnings": []}
}
```

## output_contract 契约处理与字段自检

- `case.json` 的 `output_contract` **原样复制**到 `result.json`。
- `figure_svg`/`figure_png`（或含 `svg`/`png` 的键）填全部图的路径列表，不只第一张。
- `style_config` 填 `{"path": "style.json", "sha256": "...", "style": { ... }}`；若契约描述为路径字符串，则填 `"style.json"`。
- `style_report` 填 `{"path": "style_report.json", "sha256": "...", "summary": {}, "consistency": {}, "figures": []}`；若契约描述为路径字符串，则填 `"style_report.json"`。
- `issues` 填已修复问题列表（按图与类别聚合，含 `fix`、`count`、`examples`），完整明细在 `issues.json` 与 `style_report.json`。
- 每个契约键做类型检查并写入 `contract_compliance.type_checks`；无法映射的键保留 `null`、列入 `unmapped` 并在 `anomalies` 标记 `contract`，不擅自改键名、不把未产出的文件写进 `artifacts`。
- 不伪造结果：缺输入写 `empty`，结构错误写 `error`，缺失数据写 `missing`/`anomalies`。

## 状态语义

- `ok`：核心产物齐全，独立校验通过，没有未解决项。
- `partial`：核心产物存在，但有渲染失败、未解决异常或格式降级；必须在 `uncertainty`/`anomalies` 说明。
- `empty`：没有可用输入；不生成假图。
- `error`：输入不可读/结构错误；尽量写 `result.json`，`validate.py` 退出 1。

## 校验

`validate.py` 检查：产物存在、sha256、契约原样与字段/类型、`fixed`/`anomalies` 分列与数量一致、SVG/PNG 尺寸/DPI/非空白、数据几何前后一致、每个文本角色字号、每个线宽角色线宽、面板编号唯一性、逐图 evidence 与 result.evidence 覆盖。结构错误退出码 1；未知契约键与少量边界项只告警并在 `anomalies` 留痕。
