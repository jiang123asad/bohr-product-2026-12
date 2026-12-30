# 输出契约

ai-e194e609

## 公共字段

| 字段 | 类型 | 含义 |
|---|---|---|
| `case_id` | string | 从 `case.json` 原样复制 |
| `challenge_id` | string | 固定为 `ai-e194e609` |
| `skill_version` | string | 包版本 |
| `status` | `ok` / `partial` / `empty` / `error` | 如实完成状态 |
| `output_contract` | object 或 null | 输入契约原样复制，不归一化 |
| `contract_compliance` | object | `filled`、`unmapped`、`null_keys`、`selfcheck` |
| `contract_selfcheck` | object | 逐字段 `present` / `non_null` / `type`，以及 `missing`、`null`、`filled`、`ok` |
| `summary` | string | 一两句说明目标数、改动数、特征数、保真结论 |
| `artifacts` | array | 每个输出文件的路径、相对路径、kind、SHA-256、字节数 |
| `evidence` / `evidence_log` | array | 可回指的定位与依据 |
| `uncertainty` | array | 已知限制、待复核与未决问题 |
| `missing` | array | 需作者补的项：flagged 特征、待复核项、缺失输入 |
| `sources` | array | 输入路径、哈希与 `ok`/`missing` |
| `change_records` | array | 动作、版本与确定性时间标记 |
| `validation` | object | `ok`、`errors`、`warnings` |

## 任务字段

- `manuscript` / `main_result`：仅目标段被替换、其余段落逐字保持的成稿。
- `before_manuscript`：原始稿件，用于 diff 与回读。
- `targets`：每个目标的 `id`、`paragraph_id`、`chars`、`source`（`case_targets` / `docx_label` / `docx_highlight` / `paragraph`）、`highlight`、`locked`。
- `replacements`：逐目标 `id`、`original`、`revised`、`changed`、`status`、`reasons`，可直接替换。
- `fidelity_checklist`：逐目标核对表行：`original`、`revised`、`changed`、`status`、`actions`、`change_reasons`、`checks`（11 组状态）、`check_items`、`pending_review`、`errors`、`char_delta`。
- `sentence_changes`：逐句 `target_id`、`index`、`action`（kept/revised/deleted/merged_or_deleted/added）、`original`、`revised`、`reason`。
- `feature_ledger` / `features`：span 级记录，含 `locator`、`quote`、`sentence_before`、`sentence_after`、`action`、`replacement`、`rationale`、`meaning_risk`、`severity`、`preserved`。
- `feature_checklist`：14 个 AI 特征维度及本次 `found`、`remaining_after`。
- `fidelity`：全局报告（数字、引文、引语、术语、限定、强度、否定、分组结论、逐目标摘要、核对表状态计数）。
- `stats`：全局与逐目标的字数、词数、句数、相似度、改写前后特征数。
- `scope_check`：`locked_scope_ok`、`target_paragraphs`、`changed_paragraphs`、`out_of_scope_changed`、`readonly_paragraphs`。
- `unchanged_targets`：未改动目标及理由（原句已清楚或配置锁定）。
- `declined_edits`：`keep` / `flag` 的 span 及理由、风险。
- `config_used`：语言、体裁、语气、范围、锁定项、作者要求与只读规则。
- `diff_text`：统一 diff 文本；`edit_diff.patch` 为文件。
- `reconstruction`：`in_place` 或 `target_sections` 与替换段落数。

## 产物（/app/output）

`edited_manuscript.md`、`before_manuscript.md`、`replacements.md`、`fidelity_checklist.md/.csv`、`sentence_changes.md`、`feature_ledger.csv/.json`、`ai_feature_checklist.json`、`stats.json`、`edit_diff.patch`、`fidelity_report.json`、`result.json`（另有 `validate.py --report` 的 `validation.json`）。

## 状态语义

- `ok`：全部目标已处理，改写后无保真错误、无 flag、无待复核项。
- `partial`：已产出成稿与核对表，但存在 flagged（作者裁定）、needs_review（复核项）或保真 error；`uncertainty` 与 `missing` 说明原因。
- `empty`：没有稿件文本也没有目标段；不编造内容。
- `error`：输入无法读取或运行无法开始；不声称有部分产物。

目标行状态：`ok` 改后通过；`unchanged` 原样保留；`locked` 配置锁定；`flagged` 需作者裁定；`needs_review` 有复核项；`error` 保真失败。

## 不变量

1. `output_contract` 原样复制，未知键置 `null` 并列入 `unmapped`，`contract_selfcheck` 记录缺失与空值。
2. `artifacts` 中每个路径存在且 SHA-256 与文件一致。
3. 目标段外段落逐字不变（`scope_check.locked_scope_ok`）。
4. 不改写数字、引文、引语与术语；不新增否定、因果或强论断；不删除计划/示例标记、条件与边界。
5. 同一输入产生相同顺序的 id 与字节。
6. 缺失的输入是 `null` 或空，不猜测；需作者决定的内容进 `missing`。
7. `validate.py` 重新读取输入与产物，不只看 `result.json` 的自述。
