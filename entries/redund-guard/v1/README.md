# defensive-free-discussion-drafter 讨论起草与冗余防御性表达预防

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载（安装在 `/skills/weekly-skill`），脚本可在本目录单独调用。输入为 `/input/case.json`、可选的 `task.md` 与同目录/素材目录的实际记录；输出写到 `/app/output`，工作文件写到 `/app/work`。文中示例与测试均为合成数据，不代表正式案例。更换规则需保留版本并重新测试。

推荐流程：`run.py` 生成保守基线与全部审计产物 → 阅读 `rewrite_audit.json/csv`、`lint_report.csv`、`contract_checklist.json` 与 `discussion.md` → 必要时准备代理改稿并用 `--edits` 走原子门禁 → `validate.py` 独立复核 → 核对 `result.json` 后交付。默认逐句先判证据状态再入稿，不做“先写后删”；必要限定、阴性结果、数字与引用不因 lint 被删。

## run.py

输入 `--input case.json`、`--task task.md`、`--out /app/output`、`--work /app/work`，可选 `--edits agent_draft.md` 与 `--materials 路径`。从 `materials`、`research_records`、`records`、`findings`、`observations`、`evidence`、`notes`、`data` 或嵌套键收集记录；记录可为带 `id/status/type/locator/text` 的字典列表或可读文档（txt/md/csv/tsv/json/tex/bib/docx，PDF 仅在 `pypdf` 可用时）。提纲取自 `outline`、`outline_items`、`discussion_outline`、`points`、`bullets`。语言只读取显式 `language` 或 `output_contract.language`，`zh` 只本地化六个固定标题，不改变事实与章节 id。字数范围取自 `word_range/word_limit/length` 或 task.md。

切分与状态：每条记录按段落、句子切分，locator 为 `record_id¶1§段.句`，同时记录父记录规范化文本的 `source_start/source_end`。status 规范为 `reported/limitation/future/unverified`（输入声明优先，否则按显式线索）；role 分为 finding、interpretation、background、limitation、future、conclusion、unverified。未核实记录与未核实提纲只进 `suppressed`、`rejected_items` 与 `lint_report.csv`，不进正文、证据池，也不佐证其他句子；声明为 limitation/future 的记录可作为自身有限命题的直接证据。

入稿前 lint：`defensive.py` 的命名规则在句子进入草稿前运行，中英文 `*_zh` 规则归并到同一类别与同一 keep/remove 判定。空壳铺垫（it is important to note / 值得指出）、双重 hedge（may potentially / 可能或许）、无来源替代解释（several factors may have contributed / 可能存在其他因素）、泛泛告诫（应谨慎解读）、无具体缺口的未来套话（further research is needed / 需要进一步研究）会被移除；设计边界、阴性结果、报告过的资源约束、带具体研究缺口的未来建议保留。清理操作按从右到左事务式应用，若会丢失数字或引用则取消改写并把该 issue 改为 `needs_review`，整句保留。`--edits` 代理稿需章节结构一致且每句精确对应已支持来源或已批准基线措辞，并过同一 lint；任一失败整份拒收，安全基线保留为 `discussion.md`，`edit_gate.status=rejected`、`status=partial`，被拒句写入 `blocked_before_entry` 与 `rejected_items`。

正文与审计：按 Principal findings、Interpretation、Comparison with prior work、Limitations、Future directions、Conclusion 顺序只输出非空章节。`claim_map` 每句带 `record_id`、`locator`、`source_text`、`source_span`、`draft_span`、`draft_locator`（section、paragraph、sentence、line、char_start、char_end）；`evidence/evidence_log` 每行带 `quote`、`quote_span`（父记录字符起止）与同一 `draft_span/draft_locator`。`rewrite_audit` 每输入句一行，字段含 `action`、`before`、`after`、`changed`、`removed_spans`、`review_spans`、`preservation`（numbers/citations 是否保留、anchor_tokens_missing、content_token_retention、meaning_check）与 source_span；另有 `rewrite_summary` 计数、`unchanged_items` 与 `rejected_items`。`rewrite_audit.json/csv`、`claim_map.json`、`lint_report.csv`、`checklist.md/json`、`contract_checklist.json` 与 `result.json` 一并写出，所有 artifacts 记路径、字节与 SHA-256。meaning_check 失败会把 status 降为 partial 并写入 uncertainty。

契约自检：`output_contract` 原样复制，支持 `fields` 列表（字符串或带 `name/type/required` 的对象）、映射与直接键；未知键置 null 并在 `contract_compliance.unmapped` 与 `contract_check` 中记 warn；声明类型支持 string/array/object/number/integer/boolean/any。`contract_checklist.json` 与 `result.json` 的 `contract_check` 逐字段记录 expected_type、present、actual_type、type_ok、status 与 counts；存在缺失字段或类型不符时 `ok=false`、`status=partial`。

    python -B /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work

不适用于编辑已成型的存量手稿、判断请求是否应触发编辑、术语/LaTeX/AI 特征处理。缺记录且无提纲返回 `status: empty`；输入不可读返回 `status: error`，均不补造正文。

## validate.py

输入 `--input case.json --result /app/output/result.json --report /app/output/validation.json`。独立重读输入并核对：case_id、status、challenge_id、output_contract 原样保留与逐字段自检（重算 presence/type 并与 result.contract_check、contract_checklist.json 比对）；artifact/source 存在与 SHA-256；claim 的 source_span 与父记录偏移、draft_span 与 discussion.md 切片；evidence 的 quote 与 quote_span 切片、draft_span；evidence/claim 计数与 id 对应；未核实记录或提纲是否进入正文；草稿数字是否超出材料；mapped claims 的残留阻断 lint；D1-D8 与 status 一致性；rewrite_audit 是否覆盖每个输入句一次、before/after 与输入/草稿一致、保留原意与数字引用检查、suppressed/blocked 行与 edit_gate/suppressed 一致、rewrite_summary 与 unchanged_items/rejected_items 计数一致；rewrite_audit.json/csv 存在。退出 1 表示结构性 error，warning 写入报告但不失败。

    python -B /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json

## selftest.py

在临时目录用 `examples/mini_case.json` + `examples/none.md` 跑完整流程，并断言：英文基础样例 status=ok、72 词、5 claims/evidence、3 suppressed、D1-D8 全通过；evidence quote_span 与 draft_span 切片、contract_check 7/7 ok 与 contract_checklist.json；rewrite_summary 与 unchanged/rejected 条目；无来源代理稿被拒且写 blocked_before_entry、安全基线仍干净并 validate 通过；结构保持的代理稿被接受；混合句清理为 `Flux declined by 38%.` 且数字与 meaning_check 通过；含未知契约键的合成样例只报 warn 且 validate 通过；声明类型不符的契约被判失败且 validate 以非零退出；中文规则、未核实抑制、空输入与缺失输入各自跑通。输出 `SELF-TEST PASS` 表示通过。

    python -B /skills/weekly-skill/scripts/selftest.py

## defensive.py 核心规则

独立模块，可被编辑/路由 Skill 复用。`classify_text(text, evidence_text)` 对每个候选句返回 issue：`kind` 为 necessary/redundant/unverified/overgeneralized/needs_review；`category` 含 empty_framing、double_hedge、unsourced_alternative、generic_caution、resource_disclaimer、opinion_hedge、vague_qualifier、generic_future_work、repeated_limitation、overgeneralized、unverified；`*_zh` 通过 CATEGORY_ALIASES 归并。`has_named_future_gap` 要求泛泛未来套话之外仍有具体研究对象或动作。`apply_issues` 事务式改写并调用 `_preserves_research_tokens` 守住数字/引用；`_needs_preservation_review` 把被取消的改写改标 needs_review。中英文规则共享同一判定，避免中文命中落入永久 needs_review。

## selftest.py 与 examples

本包以 `scripts/selftest.py` 作为端到端回归；每个测试都用合成输入，不包含任何正式案例答案。`examples/mini_case.json` 与 `examples/expected.md` 均明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`；`examples/none.md` 表示该合成样例不使用 task.md。测试覆盖见上节。

## 设计参考

- [proselint](https://github.com/amperser/proselint)：命名检查、精确 span 与结构化诊断字段。
- [write-good](https://github.com/btford/write-good)：窄 lint 规则、index/offset 建议与显式白名单例外。
- [sciwrite](https://github.com/labarba/sciwrite)：Discussion 先给答案、再陈述局限的章节要求。
- [academic-writing-skills](https://github.com/WenyuChiou/academic-writing-skills)：证据锁定、区分确认结果与作者锁定术语、对缺失来源和数字提示。

以上均为公开软件/体例参考，不是科学权威，也不是运行期依赖；本包无网络调用、无第三方运行依赖、无凭证。

## 限制与维护

- 不编造过渡、解释或局限；正文可能带有记录句拼接痕迹，需要作者润色。
- 不检索文献，也不判断某条局限是否穷尽；lint 为词面规则，领域特有措辞可能漏检并保留。
- 代理门禁只接受精确来源/基线措辞，不接受新的改写措辞；拒绝后只保留安全基线。
- 规则确定；修改规则须同步更新 `references/method.md`、`validate.py`、`selftest.py` 与 `examples/expected.md`，并重跑 `selftest.py`。
- 保持包内少于 50 个 UTF-8 文本文件、单文件不超过 500 KB、总计不超过 2 MB；不加入 PDF/DOCX/图片、凭证或正式案例答案。
