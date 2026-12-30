# 失败模式

challenge-b54a152b

| # | 情况与行为 |
|---|---|
| 1 | 无记录且无提纲：`status: empty`；不写泛泛讨论；仍写诚实结果壳、空 rewrite_audit 与 contract_check。 |
| 2 | 提纲条目标为未核实：组稿前抑制，排除出证据池，写入 `suppressed`、`rejected_items` 与 `lint_report.csv`，不转成缺陷。提纲文字不因存在就进入正文。 |
| 3 | 记录同时含发现与模糊 caveat：保留发现，移除 caveat，在 `rewrite_audit` 记 `cleaned`、before/after 与 removed_spans，并检查数字/引用与锚点词保留。 |
| 4 | caveat 含数字或引用：绝不删除数字；取消改写或整句保留并标 `needs_review`，写进 review_spans 与 lint_report。 |
| 5 | 代理 `--edits` 加入无来源句或改动章节结构：整份候选入稿前拒收，保留安全基线，记录 `blocked_before_entry` 与 `rejected_items`，status 为 `partial`。 |
| 6 | 中文 `*_zh` 检测与英文规则共享同一 canonical 决策与证据例外；不因语言落入永久 `needs_review`。 |
| 7 | 空/错误结果壳无需 discussion.md 校验；非空运行仍要求正文、claims、直接证据行与 rewrite_audit。 |
| 8 | output_contract 含未知键：置 null 并列入 `contract_compliance.unmapped`；`contract_check` 记 warn、`ok` 保持 true；validate.py 记入 checks 但不把它当结构错误。 |
| 9 | output_contract 字段缺失或声明类型不符：`contract_check.ok=false`，状态降为 `partial`，`validate.py` 退出 1；不静默改写契约或伪造类型。 |
| 10 | cleaned 句的 meaning_check 失败（丢失数字/引用/锚点词或 after 为空）：状态降为 `partial`，写入 uncertainty，validate.py 报 error。 |
| 11 | 数字或引用清理保护触发：issue 改为 `needs_review`，整句保留，rewrite_audit 记 `preserved_for_review`，不冒充 cleaned。 |

## 通用规则

- 抛出异常前先写 partial `result.json`，绝不让输出目录缺少 status。
- 区分 `empty`（无内容可做）、`error`（输入不可读）、`partial`（部分完成或存在未解决标记）与 `ok`。
- 缺失可选字段不是错误；缺失必需事实记录在 `missing`，不猜测。
- 两个给定来源冲突时记入 `uncertainty`，脚本不静默选择。
- 权限失败、不可读归档、缺少引擎记为软件状态，不写成科学发现。
- Skill 从不发起网络调用，也从不索要凭证。
