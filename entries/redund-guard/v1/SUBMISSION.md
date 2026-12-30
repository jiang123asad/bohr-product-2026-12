# SUBMISSION — 科研写作｜讨论起草中的冗余防御性表达预防（challenge-b54a152b）

作品：`defensive-free-discussion-drafter` Skill。

## 好任务

这个 Skill 面向“讨论部分还停在空白页”的起草时点：输入是研究记录、来源状态明确的讨论提纲、文体与字数要求，输出是可直接继续编辑的完整讨论正文，以及可回查的逐句证据映射、入稿前 lint 记录与改写前后审计。它要解决的不是把成稿里的 hedge 数量删少，而是在写第一句之前就分清：哪些是已报告发现，哪些是必须保留的设计边界或阴性结果，哪些只是尚未核实的提纲问题，哪些是未来建议。

典型输入如 `/input/case.json` 中的 `materials` 记录列表、`outline` 提纲、`word_range` 与 `output_contract`，配合 `task.md` 的文体和范围要求。期望产出是干净可编辑的 `discussion.md`（不含来源表或自评表），同时由执行器留档 `result.json`、`claim_map.json`、`evidence`、`lint_report.csv` 与 `rewrite_audit`。

明确不处理：已经成型手稿中的存量 caveat 清理、判断一个请求是否应触发编辑、术语表/LaTeX/AI 特征编辑、文献检索或对某条局限是否穷尽的科学判断。

这个任务值得做，因为多数冗余防御性表达是在起草阶段被引入的：提纲里一句待核实的“会不会还有别的因素”，会被写成研究已经存在的缺陷；几句没有材料支持的退让，又会让有依据的发现显得含糊。把证据状态与入稿前 lint 固化进流程，能在源头避免这两类失败。

## 好作品

### 入口与运行方式

入口是 `SKILL.md`，其中定义记录状态、角色判定、入稿前 lint、直接来源例外、逐处证据定位、改写前后审计与 D1-D8 阈值。使用者运行：

1. `python -B /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work`
   - 读取真实材料与契约，先写出保守基线：`discussion.md`、`discussion_annotated.md`、`claim_map.json`、`lint_report.csv`、`rewrite_audit.json/csv`、`checklist.md/json`、`contract_checklist.json` 与 `result.json`。
2. 可选：在 `/app/work` 准备代理改稿，运行同一入口加 `--edits agent_draft.md`，走整份候选的原子入稿门禁。
3. `python -B /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`
   - 独立重读输入与产物，逐项处理 error/warning。
4. `python -B /skills/weekly-skill/scripts/selftest.py`
   - 在临时目录用合成样例跑端到端回归，输出 `SELF-TEST PASS`。

### 脚本与文件分工

- `SKILL.md`：入口 frontmatter 与操作契约；`README.md`：各脚本输入输出、异常、限制与复现命令；`SUBMISSION.md`：本说明。
- `scripts/run.py`：收集记录并按段/句切分，保留 record_id、locator 与父记录字符偏移；规范化状态与角色；调用 `defensive.py` 做入稿前 lint；处理未核实提纲；按章节顺序组成正文；写 claim/evidence 映射、草稿与来源字符定位、rewrite_audit 前后对照与保留原意核查；可选代理稿原子门禁；调用 `core.finalize` 写 result 与契约自检。
- `scripts/defensive.py`：共享的防御性表达分类与事务式改写；中英文规则同路径判定，区分 necessary/redundant/unverified/overgeneralized/needs_review；数字或引用会丢失时取消改写并保留原句。
- `scripts/core.py`：文档读取、切句、数字/引用提取、确定性 JSON/CSV/Markdown、契约原样复制、逐字段契约自检（`build_contract_check`）、artifacts 哈希与 result 壳体。
- `scripts/validate.py`：独立重读输入，核对证据 quote 与 quote_span、claim 与草稿 draft_span、引用计数、未核实泄露、残留防御性表达、D1-D8、rewrite_audit 覆盖与保留原意、unchanged/rejected 清单与契约逐字段 presence/type。
- `references/method.md`、`references/output-contract.md`、`references/failure-modes.md`：决策规则、字段/不变量与失败模式；`examples/mini_case.json`、`examples/expected.md`、`examples/none.md`：合成演练数据与预期。

### 关键设计

- **先判证据状态，再写正文**：`reported/limitation/future/unverified` 分开；未核实条目只进 suppressed、rejected_items 与 audit，不进正文、不进证据池、不佐证任何 caveat。声明为 limitation/future 的记录可作为自身有限命题的直接证据。
- **必要限定不自动算多余**：保留设计边界、阴性结果、样本/条件范围、报告中明确的资源约束与带具体研究缺口的未来建议；判据是证据与范围，不按否定词数、删除字数或范文相似度计分。
- **入稿前 lint 与数字保护**：空壳铺垫、双重 hedge、无来源替代解释、泛泛告诫和无缺口未来套话在句子进入草稿前被移除；任何清理若会丢掉数字或引用即取消并标 needs_review，整句保留。
- **逐处证据定位**：claim 与 evidence 都带 record_id、locator、父记录 `quote_span/source_span` 与草稿 `draft_span/draft_locator`（段、句、行、字符起止）；`validate.py` 重读输入与 `discussion.md` 后逐处切片核对，而不只做字符串包含。
- **改写前后对照与保留原意**：`rewrite_audit.json/csv` 对每句给出 action、before、after、removed_spans、review_spans，以及 numbers/citations 多重集保留、anchor_tokens_missing、content_token_retention 与 meaning_check；`unchanged_items` 列未改句，`rejected_items` 列未核实、被抑制与被拒改句，`rewrite_summary` 给出计数。meaning_check 失败会把 status 降为 partial。
- **output_contract 字段自检**：契约原样保留，支持 `fields` 字符串/对象列表、映射和直接键；未知键置 null 并列入 unmapped 与 warn；`contract_checklist.json` 与 `result.contract_check` 逐字段记录 expected_type、present、actual_type、type_ok 与 status；字段缺失或类型不符则 `ok=false` 且 status 降为 partial，validate.py 独立重算并退出 1。
- **代理稿原子门禁**：候选必须保持基线章节结构，每句精确对应已支持来源或已批准基线措辞并通过同一 lint；任一失败整份拒收，安全基线留在 `discussion.md`，`edit_gate.status=rejected`、`status=partial`，被拒句写 blocked_before_entry 与 rejected_items。

公开设计参考：[proselint](https://github.com/amperser/proselint)（命名检查、精确 span、结构化诊断与可选规则）、[write-good](https://github.com/btford/write-good)（窄规则、index/offset 建议与显式例外）、[sciwrite](https://github.com/labarba/sciwrite)（Discussion 先给答案再陈述局限的章节要求）与 [academic-writing-skills](https://github.com/WenyuChiou/academic-writing-skills)（证据锁定、区分确认结果与作者锁定术语、缺失来源/数字提示）。这些是软件与体例参考，不是科学权威，也不是运行期依赖；本包没有网络调用或第三方运行依赖。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数、相对基础 Agent 的分数增益或人工审阅结果。** 以下均为本地合成测试，仅说明工程路径可复现，不代表正式案例表现。

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 英文基础合成样例 | status=ok；72 词（70-260）；5 claims / 5 evidence；3 suppressed（2 unverified + 1 无来源 caveat）；D1-D8 全 pass |
| 逐处证据定位 | 7 条 evidence 的 quote_span 切片与父记录一致，claim/evidence 的 draft_span 切片与 discussion.md 一致，validate.py 0 error |
| 改写审计 | mini_case 为 5 unchanged + 1 suppressed_unverified + 1 suppressed_redundant；混合句样例把 `Flux declined by 38%, although several factors may have contributed.` 清理为 `Flux declined by 38%.`，cleaned=1、numbers_preserved=true、meaning_check=pass |
| 契约字段自检 | mini_case 为 7/7 ok；含未知键的合成契约 1 warn、0 fail、ok=true；声明 `manuscript` 为 array 的合成契约被判 fail，validate.py 退出非零 |
| 代理稿门禁 | 保留结构的受支持代理稿被接受且 claims/evidence 仍为 5/5；加入无来源 caveat 的代理稿整份拒绝，status=partial，写 blocked_before_entry 与 rejected_items，安全基线正文未被污染 |
| 中文回归 | 中文标题本地化、必要限定与有名未来缺口保留、泛泛未来套话与未核实内容不进正文、3 claims/evidence、validate.py 通过 |
| 空输入/缺失输入 | 分别返回 status=empty 与 status=error，validate.py 均通过，不伪造正文 |

已知限制：不编造材料中没有的过渡、解释或局限；正文可能保留记录句拼接痕迹，需要作者润色；不检索文献，也不验证某条局限是否穷尽；lint 是词面规则，领域特有措辞的细微 hedge 可能漏检并原样保留；代理门禁只接受精确来源或已批准基线措辞，不接受新的改写措辞。以上仅在合成数据上验证，正式案例的覆盖仍需平台运行检验。
