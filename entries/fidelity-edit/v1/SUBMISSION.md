# 好任务

编辑已经圈定科研段落（Word 中编号 E01—E08、黄色高亮标出 AI 式表达），要的不是“改不改”的判断，而是一版可直接替换原文的成稿：在段内重组信息、压缩无效重复、把抽象表态落到具体命题，同时保住原研究的事实、条件、引文落点、证据关系与论断力度。只删套话或换近义词会丢保护点，整段自由重写又会漂移含义；本 Skill 针对的正是这道“改得更好且改得可核对”的任务。它不处理是否该改的分诊、从材料起草新段落、翻译、查重，也不改未编号段落、法律/医疗安全声明或审稿回复信。

# 好作品

入口 `SKILL.md` 给出流程、14 维 AI 特征清单（模板化连接词、空洞评价、抽象三连、对举否定、套式总结、叠加限定、破折号、无出处泛化、机械罗列，以及需人工判断的重复报告、名词化堆叠、无数据评价副词、分词尾巴、新颖性套话）、保真红线与专项检查。`features.py` 是确定性检测器：把特征识别为带段落/句子/字符定位的 span，并输出维度清单。`run.py` 先读取 case、Word 编号段与高亮、语言/体裁/锁定范围/作者要求配置，再生成基线改写；代理按 SKILL 写 `/app/work/edits.json`（整段替换或逐特征 keep/rewrite）后重跑，即得到可直接粘贴的 `replacements.md`、逐句“原文/改后/理由”的 `sentence_changes.md`、逐目标 11 组核验的 `fidelity_checklist.md/.csv`、`feature_ledger`、`ai_feature_checklist.json`、`stats.json`、`edit_diff.patch` 与 `result.json`。`fidelity.py` 只用纯函数比较改写前后的数字/单位、引文、引语、术语、否定、限定语、论断强度、因果、条件、外推边界、研究状态（计划/示例/观测/解释），丢失或增强即 error，台账解释得了的减少记 expected，其余进待复核；`unchanged_targets` 与 `declined_edits` 记录未改与拒改理由。`validate.py` 独立重读 case 与结果，复检核对表每一行、锁定范围、diff、产物哈希与 `output_contract` 字段自检；`selftest.py` 用合成样例回归。`references/` 记录决策规则、输出契约与失败处理。

# 好效果

下列结果由本地合成测试验证，不代表正式案例分数或人工审稿效果。

`python scripts/selftest.py` 打印 `SELF-TEST PASS`：六目标合成案例（模板化连接词、空三连、拔高、not-X-but-Y、双层限定、破折号）产出 13 行特征台账、6 行核对表（5 行 ok，1 行 flagged）、6 条可替换稿与逐句对照；数字 3 个前后一致，E04 的否定减少与 E05 的限定减少均记为“已解释”，`scope_check.locked_scope_ok` 为真，`contract_selfcheck.ok` 为真，`validate.py` 无 error/warning；特征总数由改写前降至改写后。作者 keep 覆盖后 flagged 消失、状态转 ok；空输入为 empty，缺输入为 error；`locked_targets` 配置下 E06 状态为 locked 且逐字未改。纯函数样例中，丢数字、换引文、改引语、把计划写成已完成、加否定、丢条件、丢边界、加因果均被 `check_target` 判 error，新增限定语进 review，合法的中性改写与有解释的否定/限定减少通过。另用合成的带编号、黄色高亮与未编号只读段的 docx 走通 run/validate：三个编号段的 E 前缀保留，未编号段逐字未改，锁定范围检查通过。

仍会失败或受限的情况：规则为词汇与 span 级，反讽、领域修辞、跨段论证与重复报告/名词化/评价副词的取舍需代理逐段判断；简写、同义术语与未列入词表的条件/边界表达可能漏检；改写文本若由代理大幅重组，需以 `fidelity_checklist` 的待复核项为准人工回读；工具不验证引文真伪，也不翻译或查重。
