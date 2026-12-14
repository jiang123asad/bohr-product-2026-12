# 输出契约：G03 局部修改与版本保真

## 必需产物

| 文件 | 内容 |
|---|---|
| `versions/*` | 每轮已提交版本快照；保持输入对应的 SVG/PNG/JPEG 真实格式 |
| `figure.svg` | SVG 输入的最终版本；栅格输入不要求此文件 |
| `figure.png` | SVG 最终预览，或 PNG 输入的最终图 |
| `figure.jpg` | JPEG 输入的最终图；不伪装成 PNG/SVG |
| `before.png` | 实际 base 渲染/解码图，用于对照 |
| `comparison.png` | 实际 BEFORE/AFTER/DIFF 三联图；仅展示面板可缩放 |
| `pixel_diff.png` | 同尺寸时的原尺寸精确 RGBA 差异图；尺寸不同则不产出 |
| `comparison.json` | 对照来源哈希、渲染器、尺寸、变化数与 bbox |
| `diff.patch` | SVG base→final unified diff；raster 中指向像素证明 |
| `version_manifest.json` | 版本链与哈希 |
| `changes.json` | edit 级结果 |
| `result.json` | 标准结果契约 |
| `result.json` | 统一结果契约（见下） |

## result.json 最小字段

```json
{
  "case_id": "...",
  "challenge_id": "challenge-0000dcf9",
  "skill_version": "1.1.0",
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

- `ok`：全部必需编辑完成，核心产物齐全且渲染/真实格式可读，独立校验通过，契约必需字段均已映射，没有未解决项。
- `partial`：核心产物可能存在，但有必需编辑失败/轮次回滚、渲染失败、格式降级、契约必需字段 `unmapped` 或其他未解决项；必须在 `uncertainty`/`validation` 说明。
- `empty`：没有可用输入；不生成假图。
- `error`：输入不可读/结构错误；尽量写 `result.json`，`validate.py` 退出 1。

## 契约处理

- `case.json` 的 `output_contract` **原样复制**到 `result.json`。
- 能识别的键写入对应字段；`diff` 显式映射为 `diff.patch`，`before_after`→`comparison.png`、`pixel_diff`→`pixel_diff.png`、`comparison_report`/`comparison_json`→`comparison.json`、`before_png`/`after_png`→对应真实预览；语义字段优先于泛化扩展名匹配。
- 不能识别的必需键保留 `null`，列入 `contract_compliance.unmapped`/`required_unmapped`，并使整体状态不得为 `ok`。
- 不擅自改契约键名，不把未产出的文件写进 `artifacts`。

## 校验

`validate.py` 检查产物存在、sha256、契约原样与必需映射、版本父链/回滚一致性、SVG 保护子树与目标外字节、PNG 全通道像素、JPEG 真实格式和编码漂移，以及渲染结果与整体状态。它还会独立重算 before/after 的 RGBA 变化数与 bbox，并核对 `pixel_diff.png` 的品红像素数；尺寸不同必须明确 `comparable=false`。结构或验收错误退出码 1。
