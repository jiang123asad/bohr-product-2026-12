# 输出契约：S01 XRD 双面板图稿自查与修复

## 必需产物

| 文件 | 内容 |
|---|---|
| `figure.svg` | 修复后的双面板 XRD 矢量图，保留画布尺寸、全部元素 id、曲线几何与文字元素数量 |
| `figure.png` | 从修复后 `figure.svg` 以 300 dpi 重渲染；带 dpi 元数据；像素宽度/dpi 匹配 `width_cm` |
| `issues.json` | JSON 数组；每项恰含 `element`、`problem`、`fix` |
| `result.json` | 统一结果契约（记录状态、产物哈希、来源、变更与验证） |

## issues.json 结构

```json
[
  {"element": "plabel-1-1", "problem": "峰位标注数值与 data.json 不一致（当前“31.5”，应为 30.5）", "fix": "按 data.json 将该峰位标注修正为 30.5"},
  {"element": "figure.png", "problem": "PNG 分辨率低于 300 dpi（当前 150 dpi）", "fix": "以 300 dpi 从修复后的 figure.svg 重新导出，写入 dpi 元数据并满足 像素宽度/dpi == width_cm"}
]
```

- `element` 填出错元素的 SVG id；PNG 问题固定写 `"figure.png"`。
- 同一元素的多个问题合并为一条，`problem`/`fix` 用中文分号连接，避免重复元素记录。
- 不输出不存在的误报问题；没有问题时写 `[]`。
- 旧版通用流程（`scripts/run.py`）仍写带 `issues`/`checks`/`summary` 的对象结构，
  仅在旧样例回归中使用；精确模板入口始终写上述数组。

## result.json 字段

```json
{
  "case_id": "...",
  "challenge_id": "xrd-60bd1981",
  "skill_version": "1.1.0",
  "status": "ok | partial | empty | error",
  "summary": "一句话结果",
  "output_contract": null,
  "artifacts": [{"path": "figure.svg", "sha256": "...", "kind": "svg"}],
  "sources": [{"path": "...", "sha256": "...", "kind": "figure_svg"}],
  "issues": [],
  "issues_summary": {"issues": 0},
  "change_records": [],
  "checks": {"curve_geometry_preserved": true, "element_ids_preserved": true, "text_count_preserved": true},
  "uncertainty": [],
  "missing": [],
  "validation": {"ok": true, "errors": [], "warnings": [], "checks": []},
  "evidence": [],
  "contract_compliance": {}
}
```

## 状态语义

- `ok`：核心产物齐全，PNG 渲染成功，独立检查无不变量错误；没有未解决项。
- `partial`：核心产物存在，但缺少 `data.json`、渲染器降级或存在不确定项。
- `empty`：没有 `figure.svg`；不生成假图，`issues.json=[]`。
- `error`：输入不可读或结构错误；保留可读错误信息，不伪造结果。

## 校验项

- 曲线几何哈希 `curve-geometry-preserved`。
- 元素 id 集合 `element-ids-preserved`。
- 文字元素数量 `text-count-preserved`。
- PNG 可读、非空白、dpi ≥ 300、`像素宽度/dpi` 与 `width_cm` 偏差 ≤ 0.02 cm。
- `result.json` 的 `validation.ok` 汇总上述检查。
