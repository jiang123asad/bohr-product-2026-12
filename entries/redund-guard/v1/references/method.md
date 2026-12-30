# 方法与判定规则

challenge-b54a152b

## 契约

从证据出发写讨论：先判定每条记录能支持哪类陈述，再组成正文；未解决的问题绝不写成研究缺陷，模糊 caveat 不稀释有依据的发现。只有给定材料可用于事实，不检索文献、不补造数据。

## 流程

1. 从 `materials`、`research_records`、`records`、`findings`、`observations`、`evidence`、`notes`、`data` 或可读文档收集记录。按段落与句子切分，保留父 record id、locator 与父记录规范化文本的字符起止 `source_start/source_end`。
2. 规范化每条句子的状态为 `reported`、`limitation`、`future`、`unverified`（输入声明的 status 优先于词面线索）。角色分为 finding、interpretation、background、limitation、future、conclusion、unverified：数字和结果动词偏 finding；suggest/indicate 等偏 interpretation；设计边界偏 limitation。
3. 每个候选句在进入正文前运行命名防御性表达规则。中文 `*_zh` 检测通过 `CATEGORY_ALIASES` 归并到英文类别，共享同一 keep/remove 判定。移除空壳铺垫、双重 hedge、无来源替代解释、泛泛告诫、无具体缺口的未来套话与重复局限；清理残句连接词。
4. 抑制所有 `unverified` 记录与未核实提纲，排除出证据池；写入 `suppressed`、`rejected_items`、`lint_report.csv` 与 `rewrite_audit`；绝不改写成缺陷，也不让其佐证其他 caveat。提纲文字不能顶替缺失的记录。
5. 声明的 limitation 或 future 记录是自身有限命题的直接证据；其他句子匹配证据时先移除自身文本，避免自证。泛泛未来措辞只有在记录的建议在其后点出具体研究对象/动作时才保留（例如 “further research is needed **to test natural water**”；单独的 “further research is needed” 失败）。
6. 事务式应用改写：从右到左逐 span 应用；若移除会丢失任何数字或引用（多重集比较），取消该次改写、保留原句并把 issue 标为 `needs_review`。数字/引用保护是实现规则，不只是文档约定。
7. 按顺序只输出非空章节：Principal findings、Interpretation、Comparison with prior work、Limitations、Future directions、Conclusion。显式 `language: zh` 只本地化六个标题，不改变 canonical section id 与证据映射。
8. 干净正文写入 `discussion.md`，仅含标题与段落，不含来源标记；带 `<!-- src:... -->` 的副本写入 `discussion_annotated.md`。为每句生成 `claim_map`、`evidence/evidence_log`，包含 record_id、locator、父记录 `quote_span/source_span` 与草稿 `draft_span/draft_locator`，然后跑 D1-D8。
9. 为每个输入句生成 `rewrite_audit` 行：action、before、after、removed_spans、review_spans、preservation（数字/引用多重集、anchor_tokens_missing、content_token_retention、meaning_check）、source_span 与草稿定位；`rewrite_summary` 汇总计数，`unchanged_items` 列未改/保留待审句，`rejected_items` 列被抑制、未核实与被拒改句。
10. 可选 `--edits`：要求章节结构与非空章节和基线完全一致，每句需精确匹配支持来源或已批准基线措辞，并通过同一入稿前 lint。任一失败整份拒收，保留确定性的安全基线，加入 `blocked_before_entry` 审计行并把状态置为 `partial`。
11. 契约自检：原样复制 `output_contract`，支持字段名列表或带 type/required 的对象；未知键置 null 并记入 `contract_compliance.unmapped` 与 `contract_check` 的 warn；字段缺失或声明类型不符记 fail，`contract_check.ok=false` 且状态降为 `partial`。

## 阈值

| 规则 | 含义 |
|---|---|
| D1 | 每个 finding 句都有 record id 与 locator |
| D2 | 每个 limitation 都记录在材料中 |
| D3 | 未核实提纲条目没有作为研究缺陷写入正文 |
| D4 | 正文中没有空壳铺垫或双重 hedge |
| D5 | 没有不点名研究缺口的泛泛未来套话 |
| D6 | 阴性结果与设计边界保留，未被软化 |
| D7 | 正文中每个数字都出现在材料中，清理未丢数字/引用 |
| D8 | 字数在要求范围内，或未要求范围 |

`rewrite_audit` 的 `meaning_check` 另作门槛：cleaned 句必须保留数字、引用与移除 span 之外的锚点核心词，且 after 非空；任一失败会让 status 降为 partial 并由 validate.py 报 error。未改与保留待审句 before 必须等于 after 且 meaning_check 为 pass。

## 具体规则与例外

| 规则 | 入稿前默认动作 | 例外 / 审计行为 |
|---|---|---|
| 空壳铺垫、成对 hedge | 移除铺垫或合并为单个 hedge | 保留数字/引用；否则整句保留为 needs_review |
| 无来源替代解释 / 泛泛告诫 / 资源免责 | 移除无支持候选；句首 caveat 整句移除 | 记录在材料的 limitation 或匹配证据时标 necessary；报告过的资源约束保留；数字/引用丢失则取消改写 |
| 泛泛未来研究 | 无具体研究对象/动作时移除 | 记录的建议带具体研究缺口时标 necessary |
| 模糊限定 | 无具体范围条件时移除 | 显式人群、场景、测试条件限定保留 |
| 未核实记录/提纲 | 组稿前抑制并排除出证据 | 只留在审计与 rejected_items；绝不转成缺陷 |
| 代理稿 | 仅原子接纳逐句有支持且结构一致的句子 | 任一失败保留安全基线并记 blocked_before_entry |
| output_contract | 原样保留并逐字段 presence/type 自检 | 未知键 null + warn；缺失/类型不符 fail 且 status=partial |

validate.py 独立重读输入，核对每条 evidence 的 quote、quote_span 与父记录切片，claim/evidence 的 draft_span 与 discussion.md 切片，claim id、rewrite_audit 覆盖与保留原意、unchanged/rejected 清单、契约重算与 contract_checklist.json。`empty` 与 `error` 结果壳无需不存在的正文；被拒代理稿不是安全回退的结构错误，但运行仍为 `partial`。

## 外部软件与体例参考

- [proselint](https://github.com/amperser/proselint)：README 记录命名检查、精确 span、结构化结果里的 replacement 字段与可选规则。本包借鉴这些软件设计，使用本地确定性规则；不导入 proselint，也不把风格检查当作科学证据。
- [write-good](https://github.com/btford/write-good)：README 记录 index/offset 建议、可单独选择的检查与白名单例外（如 read-only）。本包同样把检测与决策分开，并用显式例外而不是禁止所有 hedge。
- [sciwrite](https://github.com/labarba/sciwrite)：要求 Discussion 先给答案、再陈述局限；支持本包的章节顺序与先结论后边界设计。
- [academic-writing-skills](https://github.com/WenyuChiou/academic-writing-skills)：强调证据锁定、区分确认结果与作者锁定术语，并提示缺失来源和数字；支持本包的逐处定位与数字/引用保护。

以上均为公开参考，不是科学权威；无第三方运行依赖、无网络调用、无凭证，也不声称任一工具能判定科学必要性。

## 边界

- 手稿已存在、只需清理存量 caveat：不适用，应使用防御性语言编辑 Skill。
- 判断请求是否应触发编辑：不适用，应使用路由 Skill。
- 术语表、LaTeX 或 AI 特征编辑：不适用。

## 为何保守

误删有依据的表达或编造翻译，比漏检更糟：作者可以再删，但无法恢复被删的条件、数字或引用。因此所有不确定情形都是 `flag`/`preserve`/`needs_review`/`pending`，而不是自动改写。

## 可复现性

同一输入产生相同顺序与相同字节。ID 按输入顺序分配，不依赖随机种子或墙钟时间。
