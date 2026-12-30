---
name: defensive-free-discussion-drafter
description: 从研究记录、讨论提纲与文体/字数要求起草可继续编辑的讨论正文：先区分已报告发现、必要局限、未核实问题与未来建议，再在入稿前逐句做防御性表达 lint，剔除空壳铺垫、双重模糊、无来源替代解释和泛泛的未来研究套话，保留设计边界、阴性结果与数字引用；输出 discussion.md、逐句前后对照与保留原意核查 rewrite_audit、逐处证据定位 claim_map/evidence、output_contract 字段自检 contract_checklist 与结果 result.json。Use when a case supplies results, notes and an outline and asks for a complete discussion draft that keeps claims clear and boundaries evidence-based. Triggers include discussion drafting, 讨论初稿, 讨论起草, 防止冗余防御性表达, avoid defensive language, limitations paragraph.
---

# 讨论起草：先分清证据，再写正文

先读 /input/case.json、task.md 及其引用的实际文件、权限和 output_contract，按原问题、语言、文体、字数和交付字段制作验收清单。保留 case_id、全部键名、类型和枚举。只处理授权材料，以原件为准，不按文件名或领域标签猜内容。工作区为 /app/work，及早把已验证部分保存在 /app/output，明确未完成处。示例均为演练数据，不能用于正式答案。

1. 清点输入：读 /input/case.json、task.md、output_contract 与 /input/materials/，打开实际记录、提纲和附加说明，记录文件路径、SHA-256、语言、文体、字数范围与必需字段。把「已报告发现、必要局限/阴性结果、未核实问题、未来建议」四类来源和输出契约逐项抄成验收清单；缺记录或缺提纲要写明，不按标签补造。
2. 先做保守基线：运行 `python -B /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work`。脚本从 materials/research_records/records/findings/observations 或可读文档收集记录，按段落与句子切分并保留 record_id、locator 与父记录字符偏移；未核实记录和未核实提纲只进入 suppressed 与 audit，不当作缺陷，也不作为其他句子的佐证。
3. 逐句判角色与入稿前 lint：发现句靠数字和结果动词识别，解释句靠 suggest/indicate 等识别，设计边界进入局限，未来建议须点出具体研究缺口。每个候选句在进入草稿前先过 defensive.py 的命名规则：去掉空壳铺垫与双重 hedge、抑制无来源的替代解释/泛泛告诫/资源免责、清理残句；必要限定、阴性结果、报告过的资源约束与有名缺口的未来建议保留。任何清理若会丢掉数字或引用，取消该次改写并标 needs_review，原文整句保留。
4. 处理未核实与提纲：outline 中标为 unverified 的条目、记录中未核实的问题都写入 suppressed 与 lint_report.csv，永不改写成研究缺陷；提纲文字不能顶替缺失的记录。若提供 `--edits` 代理稿，按整份候选原子检查：章节结构须与基线一致、每句须精确对应已支持来源或已批准基线措辞且通过同一入稿前 lint；任一句失败整份拒收，保留安全基线并把被拒句写入 edit_gate、blocked_before_entry 与 rejected_items。
5. 独立复核：运行 `python -B /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`，逐条处理 error/warning：重读输入核对证据引文与 quote_span 字符偏移、草稿句与 draft_span、claim/evidence 计数、未核实内容是否泄入、数字引用是否新增或丢失、D1-D8 清单、rewrite_audit 覆盖与保留原意、output_contract 原样保留及逐字段 presence/type。不能消除的写进 uncertainty/missing，不静默改写。
6. 交付核对：按 output_contract 写/核对 /app/output/result.json，保留 case_id、status、summary、artifacts（含 SHA-256）、sources、evidence/evidence_log、claim_map、checklist、lint_report、suppressed、uncertainty、missing、change_records，以及 rewrite_audit、rewrite_summary、unchanged_items、rejected_items 与 contract_check。重开 JSON、CSV 与 discussion.md，核对 artifacts 路径/字节/哈希、contract_checklist.json 与各表行数一致；区别原文、改写、推论与未确认。

## 关键规则

- **先定证据状态，再造句**：reported finding、limitation、future、unverified 分开；输入声明的 status 优先于词面线索。unverified 不入正文、不入证据池、不佐证任何 caveat。
- **直接来源例外**：声明的 limitation 或 future 记录本身就是其有限命题的直接证据；其他句子不得拿自己的措辞佐证自己。
- **必要限定不自动算多余**：设计边界、阴性结果、样本/条件范围、报告中明确的资源约束和有具体研究缺口的未来建议保留；判据是证据与范围，不是否定词数量。
- **数字与引用不可牺牲**：清理任何 span 前核对 numbers/citations 多重集，丢失即取消改写，整句保留并标 needs_review；校验器同时检查草稿无新增数字。
- **逐处可回查**：claim 与 evidence 除 record_id 与 locator 外，还带父记录文本的 quote_span（字符起止）与草稿中 draft_span/draft_locator（段、句、行、字符起止）；validate.py 重读输入和草稿逐处切片核对。
- **改写前后留痕**：rewrite_audit 对每个输入句给 action（unchanged / cleaned / preserved_for_review / suppressed_unverified / suppressed_redundant / blocked_before_entry）、before/after、removed_spans、numbers/citations 保留、anchor_tokens 与 meaning_check；unchanged_items 列未改句，rejected_items 列未核实、被抑制与被拒改句。
- **output_contract 字段自检**：原样保留契约；支持列表、映射与带 type/required 的对象字段；未知键置 null 并进 contract_compliance.unmapped，contract_check 记录逐字段 presence/type/status 与计数，失败时 status 降为 partial；validate.py 独立重算并核对 contract_checklist.json。
- **代理稿原子门禁**：结构或逐句来源/ lint 任一失败即整份拒绝，安全基线留在 discussion.md；blocked_before_entry 只作审计，绝不冒充正文。
- **确定性**：同一输入产生相同顺序与相同字节；ID 按输入顺序分配，不依赖随机种子或墙钟时间。

## 专项检查

逐句区分 reported/limitation/future/unverified 并做入稿前防御性表达 lint，保留必要限定、数字与引用，写出 discussion.md、claim_map.json、lint_report.csv、rewrite_audit.json/csv 与 result.json。在工作区按 README 组织实际输入，运行 `python -B /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work`，处理每条异常。

独立复核证据 quote_span 与草稿 draft_span 是否逐处切片吻合、rewrite_audit 是否覆盖每个输入句且 meaning_check 通过、unchanged/rejected 是否齐全、D1-D8 与契约字段是否一致。在工作区按 README 组织实际输入，运行 `python -B /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`，处理每条 error 与 warning。

在合成样例上端到端复现：英文基础样例、混合句清理、中文规则、未核实抑制、拒改代理稿、空输入与缺失输入，以及契约未知键警告和类型不符失败。在工作区按 README 组织实际输入，运行 `python -B /skills/weekly-skill/scripts/selftest.py`，确认输出 `SELF-TEST PASS`。

## 输出

| 文件 | 内容 |
|---|---|
| `discussion.md` | 干净可编辑的讨论正文，仅含 Markdown 标题与段落，不含来源标记或来源表 |
| `discussion_annotated.md` | 同一正文带 `<!-- src:... -->` 来源标记，供审计，不是交付正文 |
| `claim_map.json` | 每句到 record_id、locator、source_span、draft_span、draft_locator 的映射 |
| `lint_report.csv` | 入稿前捕获的 span、类别、理由、动作与定位；拒改句标 blocked_before_entry |
| `rewrite_audit.json` / `rewrite_audit.csv` | 逐句改写前后对照、数字/引用/锚点词保留、meaning_check、未改项与拒改项 |
| `contract_checklist.json` | output_contract 逐字段自检：期望类型、presence、实际类型、status、counts、unmapped/null_keys |
| `checklist.md` / `checklist.json` | D1-D8 起草核对与 pass/fail 细节 |
| `result.json` | case_id、challenge_id、status、契约字段、claim_map、evidence/evidence_log、rewrite_audit、rewrite_summary、unchanged_items、rejected_items、contract_check、uncertainty、missing、sources、artifacts 与 change_records |

## 失败处理

| 情况 | 动作 |
|---|---|
| 无记录且无提纲 | `status: empty`；不写泛泛讨论；仍写诚实结果壳与空审计清单 |
| 记录或提纲标为未核实 | 写入 suppressed/rejected_items 与 lint，排除出证据池，不改写成缺陷 |
| 记录同时含发现与模糊 caveat | 保留发现，移除 caveat，写入 rewrite_audit 的 cleaned 与 removed_spans |
| caveat 含数字或引用 | 不删数字；取消改写或整句保留，标 needs_review，写进 review_spans |
| 代理 `--edits` 加入无来源句或改动结构 | 整份拒收，保留安全基线，`edit_gate.status: rejected`、`status: partial`、写 blocked_before_entry |
| 契约含未知键 | 置 null 并列入 contract_compliance.unmapped；contract_check 记 warn 不误报 pass |
| 契约字段缺失或声明类型不符 | contract_check.ok=false、status 降为 partial、validate.py 退出 1 |
| 输入不可读 | `status: error`，如实写 missing/uncertainty/validation，不伪造正文 |

## 限制

- 不编造记录中没有的过渡、解释或局限；正文由记录句组合，可能需要作者润色，Skill 优先可追溯而非文采。
- 不检索文献，也不验证某条局限是否穷尽；只核对给定材料。
- lint 是词面规则；领域特有措辞的细微 hedge 可能漏检并原样保留，不因此自动删改。
- 代理门禁刻意保守：只接受与基线章节结构一致、逐句有精确来源或已批准基线措辞的候选；不接纳新的改写措辞。
- 不支持 LaTeX/术语/AI 特征编辑，也不编辑已成型手稿中的存量 caveat。

## 设计参考

本实现借鉴公开的软件设计：[proselint](https://github.com/amperser/proselint) 的命名检查、精确 span 与结构化诊断，[write-good](https://github.com/btford/write-good) 的窄规则与 index/offset 例外设计，[sciwrite](https://github.com/labarba/sciwrite) 对 Discussion 先给答案、再陈述局限的章节要求，以及 [academic-writing-skills](https://github.com/WenyuChiou/academic-writing-skills) 的证据锁定与缺失来源/数字提示思路。它们只是软件与体例参考，不是判断科学不确定性是否必要的权威；证据状态与上述显式例外始终优先于词面命中。运行期不引入第三方依赖或网络调用。

## 最小合成示例

`examples/mini_case.json` 为七条合成记录与四条提纲，标签为 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。两条发现、一条解释、一条局限与一条未来建议进入正文；一条无来源替代解释与两个未核实条目被抑制。干净正文 72 词，落在 70-260 词范围，D1-D8 全通过；rewrite_summary 为 5 unchanged、1 suppressed_unverified、1 suppressed_redundant，contract_check 为 7/7 ok，详见 `examples/expected.md`。

复现命令：

```bash
python -B scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/defensive_out
python -B scripts/validate.py --input examples/mini_case.json --result /tmp/defensive_out/result.json --report /tmp/defensive_out/validation.json
python -B scripts/selftest.py
```
