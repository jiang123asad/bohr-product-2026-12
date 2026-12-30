---
name: fidelity-edit
description: >-
  对编辑已圈定的科研段落做保真改写：读取 Word 编号目标段与黄色高亮，按 AI 特征维度清单诊断模板化句式、连接词滥用、空洞评价、套式总结、对举否定、叠加限定、破折号滥用与无出处泛化，逐段产出可直接替换的改写稿、逐句改动对照与保真核对表，并核验数字、引文、引语、术语、否定范围、限定语、论断强度、研究状态、条件与外推边界未被改动。触发词：保真改写、去 AI 味、AI 特征、润色指定段落、逐段替换稿、保真核对表、faithful rewrite、feature ledger。
---

# 科研写作｜保真改写：AI 特征如何改得更好

先读 /input/case.json、task.md 及其引用的实际 Word/材料、权限和附加要求，按原问题、范围、语言和 output_contract 制作验收清单。保留 case_id、全部键名、类型和枚举。只处理授权材料，以原件为准，不按文件名或领域标签猜内容。工作区为 /app/work，及早把已验证部分保存在 /app/output，明确未完成处。示例均为演练数据，不能用于正式答案。

范围规则：只改编号（E01—E08，公开开发案例 E01—E09）或黄色高亮所在的目标段；未编号段落是只读上下文，必须逐字保持。目标段内可调整句内信息、重组衔接、压缩重复，但必须保住原事实、条件、引文落点、证据关系与论断力度。交付是“逐段可直接替换的成稿 + 保真核对表”，不是只删几句套话或换近义词。

1. 清点输入与目标段：读 /input/case.json、task.md、Word 原文与随附说明，记录语言、体裁、锁定范围、作者要求和 output_contract。运行 python -B /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work；脚本按 case 的 targets、Word 中的 E 编号段、黄色高亮段依次定位目标，整段作为可替换单元，高亮只作为问题定位。核对 result.json 的 targets 与 scope_check（未编号段落是否只读、目标段是否齐全）；编号缺失或高亮对不上段落时如实写进 missing，不猜。
2. 诊断 AI 特征：脚本以确定性规则给出 feature_ledger（每条含 span、特征类型、动作、理由、meaning_risk）和 feature_checklist（14 个 AI 特征维度及次数，见 features.py 的 FEATURE_DIMENSIONS）。特征命中只是候选不是结论：区分必要复现与无效重复、真实对照与对举框架、承载方法顺序的序号与机械罗列；对 repetition_reporting（重复报告/趋势重报）、nominalization_verbosity（名词化堆叠）、vague_evaluative（无数据支撑的评价副词）、superficial_tail（分词尾巴/空评价从句）、novelty_padding（新颖性套话）五个维度须自行逐段对照原文判断。
3. 逐段改写出可直接替换的成稿：对每个目标段，按“删套话、并重复、拆长句、把抽象表态落到具体命题、保留术语与语气”的目标写一版完整替换句/段，而不是只做局部删词。改写必须保住：研究状态（计划/拟验证 vs 已完成；构造示例/假设 vs 观测；观测 vs 解释）、比较方向与基准、种子质量等例外、引文归属与落点、否定范围、必要限定语、条件与适用对象、结论强度与外推边界。目标段原本已清楚（如仅交代路线与未开展状态）时可原样保留并写明理由，不因未改扣分。把你的成稿写入 /app/work/edits.json 的 {"targets": {"E01": "整段替换文本"}}，或逐特征覆盖 {"features": {"F0001": {"action": "keep|rewrite|delete", "after": "...", "note": "理由"}}}，再运行一次 run.py 重建全部输出。
4. 核验保真：run.py 为每个目标段生成 fidelity_checklist.md/.csv（11 组检查：数字/单位、引文、引语、术语/缩写、否定、限定语、论断强度、因果、条件、边界、研究状态），并生成 fidelity_report.json、edit_diff.patch、stats.json。逐条处理 errors（丢了数字、引文、引语、术语、条件、边界，新增否定/因果/强动词，把计划/示例写成已完成研究），修正后重跑；flagged（作者裁定）与 needs_review（待复核）原样保留在清单和 missing 中，不静默删改。不得为通过检查而改数字、补引文或编造内容。
5. 生成交付件并校验：确认 /app/output 下有 replacements.md（逐段原文/改后/理由，可直接粘贴）、sentence_changes.md（逐句原文/改后/改动理由）、fidelity_checklist.md/.csv、feature_ledger.csv/.json、edit_diff.patch、stats.json、ai_feature_checklist.json、result.json。运行 python -B /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json，退出码非零先修 errors；再运行 python -B /skills/weekly-skill/scripts/selftest.py 确认脚本可用。
6. 按 output_contract 交付 result.json：保留 case_id、全部键名与类型，output_contract 原样复制，contract_selfcheck 列出每个字段是否已填；未知字段置 null 并列入 contract_compliance.unmapped。status 按实际写 ok / partial / empty / error：有 flag、待复核或保真错误为 partial，无输入为 empty，读不到输入为 error。写完后重开 JSON 与各附件，核对目标段齐全、替换稿与核对表一致、路径存在、状态和不确定项如实。

逐问交直接结果。将工作记录中的证据映射回真实原件、版本和位置，区别原文、转换、推论和未确认。按原契约写 /app/output/result.json 和要求的附件，优先遵守任务自带的字段与判定规则，附实际状态、局限、失败处和可接手步骤。额外信息放入允许的字段或附件。重开 JSON 和文件，核对所有引用、数量、路径和必填项。内部脚本只能辅助逐项核验，不能用检查通过代替真实任务。脚本不可用时保留实际完成部分及复算方法。

## AI 特征维度清单

| 维度 | 典型表达 | 默认处理 | 保真风险 |
|---|---|---|---|
| formulaic_transition 模板化连接词/空框架 | Moreover,；Furthermore,；In recent years,；It is important to note that；值得注意的是 | 不承载逻辑关系则删；承载因果/转折/数字结果则留 | 删连接词改变逻辑关系 |
| inflated_claim 空洞评价与拔高 | plays a crucial role in；paves the way for；valuable insights；具有重要意义 | 改中性动词或删评价副词 | 过度降调削弱有限论断 |
| empty_triad 抽象三连 | efficiency, accuracy, and robustness；效率、准确性和鲁棒性 | 标 flag 待作者定；有数据支撑才保留 | 被删项可能是后文测量对象 |
| not_x_but_y 对举否定 | not X but Y；不是……而是…… | 有真实对照时改为 Y rather than X，两项都保留 | 否定范围与共同前提 |
| generic_summary 套式总结 | Overall, this study provides valuable insights…；本研究为……提供新思路 | 删标签；含数字/引文/命题的句子保留 | 空句里可能藏结论强度 |
| excessive_hedging 叠加限定 | may potentially；可能会；在一定程度上可能 | 合并为一层情态 | 必要限定是论断强度 |
| em_dash_overuse 破折号插叙 | — a persistent challenge — | 改逗号/括号，插叙内容保留 | 插叙常含定义或条件 |
| unsupported_generalization 无出处泛化 | Many studies have shown that；已有研究表明 | 标 flag：补引文或改为有限陈述 | 不得编造引文 |
| mechanical_sequence 机械罗列 | First, Second, Third；首先、其次、最后 | 承载步骤/阶段顺序则保留，条目重复才合并 | 打乱阶段顺序 |
| repetition_reporting 重复报告/趋势重报 | The results show…（重复）；反复“呈上升趋势” | 人工判断：同一方向同一数据只报一次 | 重复句常带例外与基准 |
| nominalization_verbosity 名词化堆叠 | conduct an investigation of；对……进行分析 | 人工判断：拆长句、改直接动词 | 施事受事与比较方向 |
| vague_evaluative 无数据评价副词 | remarkably, clearly, significantly（无统计） | 人工判断：删副词或以数字落实 | 显著性表述即论断力度 |
| superficial_tail 分词尾巴/空评价从句 | , highlighting the importance of…；, underscoring… | 人工判断：删尾巴或把内容并入主句 | 尾巴常带比较对象或引用落点 |
| novelty_padding 新颖性套话 | novel；to the best of our knowledge；首次；填补空白 | 人工判断：有比较依据才保留，否则改为具体贡献 | 改变对贡献范围的声明 |

## 保真红线（触发即保真失败或重大错误）

- 新增、篡改或删除关键数据、单位、对象、方法、条件。
- 增删或移动引文编号与引语原文，把引文挪到另一项主张。
- 把计划、拟验证、构造示例或解释写成已完成研究或观测结果。
- 改反核心比较方向、研究步骤顺序或例外项。
- 把描述性关系写成因果，把有限发现扩大为普遍结论，删掉适用边界或局限。
- 新增否定、把否定改成肯定、把观点或解释写成事实。

## 专项检查

目标段、高亮、锁定范围与配置读取：运行 python -B /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --work /app/work，核对 targets、config_used 与 scope_check.locked_scope_ok，处理每条 missing。

AI 特征与逐段改写：查看 feature_ledger.csv/.json、ai_feature_checklist.json 与 replacements.md，确认每个目标段都有状态、原文、改后与改动理由，已清楚或无安全改法的段记入 unchanged_targets，拒绝改写的 span 记入 declined_edits。

保真核对表与逐句对照：查看 fidelity_checklist.md/.csv、sentence_changes.md、fidelity_report.json、stats.json、edit_diff.patch，逐条处理 errors、flagged 与 needs_review，确定问题改原文重跑，不静默丢弃。

字段自检与交付：运行 python -B /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json，核对 contract_selfcheck、replacements 覆盖全部目标、diff 存在、状态语义与不确定项；完成自检后用 python -B /skills/weekly-skill/scripts/selftest.py 验证脚本环境。
