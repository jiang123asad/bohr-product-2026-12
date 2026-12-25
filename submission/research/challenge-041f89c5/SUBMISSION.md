# 提交说明 — 科研选题与创新性评估 Skill (`challenge-041f89c5` v2.0)

## 好任务

科研人员在立项、开题或投稿前必须同步回答四个环环相扣的问题：研究设想如何拆成可证伪表述、已有工作做到哪一步且是否可比、自己的增量边界究竟属于哪类创新、在现有数据/算力/经费/时间条件下是否真正可行。通用 Agent 与旧版脚本往往只给四平八稳的综述式回答，把“没检索到”误判为“无人研究”，把场景迁移夸大为方法创新，或干脆回避可行性约束核查与反面证据登记。

## 好作品

本作品构建了 **“全量先导文献取证 + 四支柱联合评估 + 确定性定量约束算术核查 + 独立逐字审计”** 决策引擎：
- **支柱 1 — 可证伪问题定义 (`problem_definition`)**：将模糊设想拆解为研究对象、自变量/因变量/混杂因子、对照基线、主指标单位、定量成功阈值与明确证伪条件；
- **支柱 2 — 多维已有工作可比性矩阵 (`prior_work_matrix.csv`)**：逐篇比对任务、对象、方法、数据规模、指标与结果，显式区分 `directly_comparable / partially_comparable / not_comparable` 及不可比原因；
- **支柱 3 — 分型创新边界与反面证据登记 (`novelty_assessment`)**：严格区分 `method_innovation / data_or_benchmark_innovation / domain_transfer / conclusion_revision / integration_engineering`，强制 `global_novelty_claim=false` 与 `live_search=false`，并专门登记挑战本设想的反面/阴性文献证据；
- **支柱 4 — 带条件可行性与定量约束算术校验 (`feasibility_assessment` & `feasibility_checks.csv`)**：按数据、算力设备、实验条件、时间窗、预算资源与伦理逐项区分“材料已证实”与“显式假设”，由 Python 确定性重算所有定量资源不等式并强制拦截违规放行，输出可执行的风险缓解方案与立项建议。

## 好效果

- **相比旧版 v1.0 的颠覆性升级**：彻底修复了旧版明确拒绝做“可行性判断”与仅做词面 Jaccard 重叠的致命缺口，完整交付四支柱决策报告、反面证据登记与确定性约束算术核验；
- **本地合成自测验证**：`python3 -B scripts/selftest.py` 端到端验证领域迁移型创新判定、反面迁移退化证据登记、150 > 100 GPU 小时预算违规拦截与逐字引文审计，全部通过（`SELF-TEST PASS`）。
