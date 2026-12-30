# 输出契约

challenge-b54a152b

## 通用字段

| 字段 | 类型 | 含义 |
|---|---|---|
| `case_id` | string | 从 `case.json` 复制，校验与输入一致 |
| `challenge_id` | string | 固定题目 id `challenge-b54a152b` |
| `status` | `ok` / `partial` / `empty` / `error` | 如实完成状态 |
| `output_contract` | object / array / null | 输入契约的原样副本，不规范化 |
| `summary` | string | 一两句话说明产出 |
| `artifacts` | array | 每个输出文件的路径、kind、note、字节数与 SHA-256 |
| `evidence` / `evidence_log` | array | 每条 claim 一行：claim_id、claim、record_id、locator、quote、quote_span、draft_span、draft_locator、match_type |
| `uncertainty` | array | 已知限制与未解决问题 |
| `missing` | array | 作者需补充的输入字段、引用或章节 |
| `sources` | array | 输入路径、SHA-256 与 `ok`/`missing`/`unreadable` |
| `change_records` | array | 动作、版本与确定性时间戳 |
| `validation` | object | `ok`、`errors`、`warnings` |
| `contract_compliance` | object | `preserved`、`filled`、`unmapped`、`null_keys`、`contract_type` |
| `contract_check` | object | output_contract 逐字段自检，见下 |

## 任务字段

- `manuscript` / `main_result` / `text`：干净讨论正文，仅标题与段落，与 `discussion.md` 一致。
- `annotated_manuscript`：带来源标记的副本，不是交付正文。
- `claim_map`：每句到 record_id、locator、status、role、section、source_text、source_span、draft_span、draft_locator 的映射。
- `evidence` / `evidence_log`：每个非空 claim 一行直接证据；`quote_span` 是 quote 在父记录规范化文本中的字符起止，`draft_span` 是 claim 句子在干净正文中的字符起止，`draft_locator` 给出 section/heading/paragraph/sentence/line/char_start/char_end。
- `language`：只复制显式输入或契约语言声明。`zh` 选择中文标题；canonical section id 保持稳定。
- `word_range`：请求的最小/最大词数或 null。
- `coverage`：records、records_used、outline_items、sections、suppressed、suppressed_unverified、suppressed_redundant。
- `suppressed`：被抑制句子的 record_id、text、reason（unverified/unverified_outline/removed_all_content）与 locator。
- `lint_report`：入稿前 span 日志；行含 record_id、role、category、kind、span、reason、action、locator；代理拒改另含 `blocked_before_entry`。
- `checklist`：D1-D8 记录列表（id、item、status、detail）。
- `rewrite_audit`：每个输入句一行（另加被拒代理句行）。字段：record_id、locator、role、status、section、action（unchanged/preserved_for_review/cleaned/suppressed_unverified/suppressed_redundant/blocked_before_entry）、before、after、changed、removed_spans、review_spans、preservation、source_span、draft_span、draft_locator。`preservation` 含 numbers/citations 前后多重集与保留布尔、anchor_tokens_before/after/missing、content_token_retention、meaning_check（pass/fail/not_applicable）与 meaning_note。
- `rewrite_summary`：总行数与各 action 计数、meaning_check_pass/fail/not_applicable 计数。
- `unchanged_items`：action 为 unchanged 或 preserved_for_review 的句子（record_id、locator、section、action、sentence）。
- `rejected_items`：被抑制、未核实或被拒改的条目（record_id、locator、text、reason、source=materials/outline/agent_draft）。
- `edit_gate`：未提供 `--edits` 时为 null；否则记录 accepted/rejected、sentences、accepted_sentences、rejected 列表、policy、candidate。拒绝保留基线并强制 `partial`。
- `edits_source`：提供代理稿时的路径。

## contract_check 与 contract_checklist.json

- 顶层 `ok`：`output_contract` 原样保留且无字段 fail。
- `verbatim_preserved`：与输入契约逐值相等。
- `counts`：fields、ok、warn、fail。
- `fields`：每项 name、expected_type、required、present、actual_type、type_ok、status（ok/warn/fail）、note。
- `unmapped` / `null_keys`：与 `contract_compliance` 对应；未知键置 null 记 warn，不算 fail。
- `warnings`：全部非 ok 字段的说明。
- 契约字段声明类型支持 string/str/text/markdown/path、array/list、object/dict/mapping、number/float、integer/int、boolean/bool、any；未声明类型按 any 检查 presence。

## 状态语义

- `ok`：请求产物在可用工具下完整；无已知结构错误与未解决标记。
- `partial`：存在真实产物，但章节、目标、引用或工具缺失/被标记，或契约自检失败、代理稿被拒、meaning_check 失败；由 `uncertainty` 与 `missing` 解释。
- `empty`：无可用输入；不编造内容。
- `error`：输入不可读或运行无法开始；不声称部分产物。

## 不变量

1. `output_contract` 原样复制，永不规范化。
2. `artifacts` 中每个路径存在且 SHA-256 与文件一致。
3. 每个事实句有输入 locator 与直接 `evidence` quote；validate.py 把 quote_span 解析回父记录切片，把 draft_span 解析回草稿切片。
4. 清理不发明、不静默删除任何数字、引用、DOI、作者、结果或翻译。
5. 同一输入产生相同顺序的 id 与相同字节。
6. 缺失可选字段为 null 或省略，不填猜测值。
7. `validate.py` 重读输入，不单独信任 `result.json`。
8. `empty` 与 `error` 运行只需诚实结果壳；校验器不要求不存在的正文。
9. `rewrite_audit` 覆盖每个输入句一次（被拒代理句另加）；unchanged/preserved_for_review 的 before 必须等于 after；cleaned 必须 meaning_check=pass 且数字/引用不丢；suppressed 行无 claim 且出现在 suppressed 与 rejected_items。
10. 契约字段全部 presence/type 可复核；contract_check 与 contract_checklist.json 可由 validate.py 独立重算。

## 契约别名

仅在目标键缺失时填入识别到的别名（如 `text`→`manuscript`、`evidence`→`evidence_log`、`uncertainties`→`uncertainty`）。未知键置 null 并出现在 `contract_compliance.unmapped`。原契约从不被修改。
