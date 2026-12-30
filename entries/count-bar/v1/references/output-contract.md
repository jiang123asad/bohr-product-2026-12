# 输出契约：S04 样本量、误差棒与统计标注

## 必需产物

| 文件 | 内容 |
|---|---|
| `figure.svg` | 分组柱状图+散点+显著性 |
| `figure.png` | 300 dpi 预览 |
| `stats.json` | 统计量与检验 |
| `issues.json` | 样本量/误差问题 |
| `result.json` | 标准结果契约 |
| `result.json` | 统一结果契约（见下） |

## result.json 最小字段

```json
{
  "case_id": "...",
  "challenge_id": "challenge-c4f793cd",
  "skill_version": "1.0.0",
  "status": "ok | partial | empty | error",
  "summary": "一句话结果",
  "output_contract": { },
  "artifacts": [{"path": "figure.svg", "sha256": "...", "kind": "svg"}],
  "sources": [{"path": "...", "sha256": "...", "role": "..."}],
  "issues_summary": { },
  "uncertainty": [ ],
  "missing": [ ],
  "change_records": [ ],
  "validation": {"ok": true, "errors": [], "warnings": []}
}
```

## 状态语义

- `ok`：核心产物齐全，独立校验通过，没有未解决项。
- `partial`：核心产物存在，但有标注/标定/格式降级或未解决项；必须在 `uncertainty` 说明。
- `empty`：没有可用输入；不生成假图。
- `error`：输入不可读/结构错误；尽量写 `result.json`，`validate.py` 退出 1。

## 契约处理

- `case.json` 的 `output_contract` **原样复制**到 `result.json`。
- 能识别的键写入对应字段；不能识别的键保留 `null`，并在 `contract_compliance.unmapped` 列出。
- 不擅自改契约键名，不把未产出的文件写进 `artifacts`。

## 校验

`validate.py` 检查：产物存在、sha256、契约原样、问题覆盖、SVG/PNG 尺寸/DPI、任务专用不变量（几何哈希/统计重算/标定/格式读取）。结构错误退出码 1。
