# 失败模式与异常处理

ai-e194e609

| # | 情形 | 行为 |
|---|---|---|
| 1 | 无稿件文本且无目标段 | `status: empty`，`missing: ["manuscript"]`，不编造改写 |
| 2 | 有稿件但无显式目标、无编号/高亮 | 处理含检出特征的段落并在 `uncertainty` 说明；无特征则保留原文 |
| 3 | 高亮或编号目标对不上段落 | 记入 `missing`，其余目标照常处理，不猜对应的段 |
| 4 | 改写会丢数字、引文、引语或术语 | 该 span 的改写不生效（`keep`），核对表 error/flag，原句保留 |
| 5 | 改写会丢否定、条件或边界 | 核对表记 error/review，修正重跑；无法安全改写则保留原文并标 `keep`/`flag` |
| 6 | 计划/示例被写成已完成研究 | 研究状态组 error；退回原句并在核对表说明 |
| 7 | 三连或无出处泛化 | 标 `flag` 待作者裁定，写入 `missing` 与 `declined_edits`，状态 `partial` |
| 8 | 目标段被配置锁定（`locked_targets`） | 逐字保留，行状态 `locked`，记入 `unchanged_targets` |
| 9 | 代理用 `edits.json` 覆盖 | 记录到 `edits`，重算保真核对表；覆盖文本同样要过检查 |
| 10 | docx 无高亮 XML 且无编号 | 回退到显式目标或含特征段落，不猜高亮范围 |
| 11 | 缺 `edits.json` | 使用确定性基线，正常产出全部文件 |
| 12 | 输入文件损坏/缺失 | `status: error`，`validation.ok=false`，`missing` 写输入路径，不声称完成 |
| 13 | 未知 `output_contract` 字段 | 置 `null` 并列 `contract_compliance.unmapped`，`contract_selfcheck` 如实标记 |
| 14 | 校验器发现 error | `validate.py` 退出码 1 并打印 JSON 报告；先修再交付 |

## 通用规则

- 抛错前先写出部分 `result.json` 与已完成产物，不留空输出目录。
- 区分 `empty`（无事可做）、`error`（输入不可读）与 `partial`（部分完成）。
- 可选字段缺失不是错误；必需事实缺失记入 `missing`，不猜。
- 两个来源冲突时记入 `uncertainty`，不静默选一个。
- 权限失败、损坏压缩包、缺少引擎属于软件状态，不当作研究发现。
- 脚本不联网、不要求凭证、不编造引文或数据。
- 规则是词汇与 span 级；超出台账的语义漂移需人工回读核对表。
