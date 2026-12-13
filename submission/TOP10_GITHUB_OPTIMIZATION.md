# Top 10 作品的 GitHub 对照与代码优化记录

日期：2026-12-13。范围严格限定为用户指定的当前 Top 10；文献筛选题 `challenge-2dd1f64c` 不在该清单中，本轮未修改。

## 结论

GitHub 上存在可参考的相邻项目，但没有发现可以直接替代这 10 个题目合同、输入适配和科学判断的通用答案。本轮仅复用方法设计：精确规则与例外、稳定定位、持久标识符去重、局部统计证据配对、实验测量反馈、像素差异验收等；未复制第三方代码，也未为参考项目增加运行时依赖。

## 每题参考与实际改动

| 作品 | GitHub 对照 | 采用的设计 | 本轮实际代码改动 |
|---|---|---|---|
| `challenge-44dab433` 防御性表达编辑 | [Vale](https://github.com/errata-ai/vale)、[write-good](https://github.com/btford/write-good) | 分离 check/scope/action；诊断保留精确 index/offset、reason 和例外 | 审计 Agent `--edits` 的绝对偏移与实际执行；拒绝空候选、无变化候选、越界删除和必要边界删除；区分 proposed/final action；validator 要求所有正文字段与 `revised.md` 一致 |
| `challenge-0467f5db` 检索覆盖与遗漏 | [ASReview Datatools](https://github.com/asreview/asreview-datatools)、[pubmed-mcp 系统综述流程](https://github.com/rsvsv/pubmed-mcp/blob/main/docs/systematic-review-workflow.md) | 持久标识符与文本去重；已知参考集 found/missing 核验；新旧查询集差审计 | 合并重复成员的互补元数据并保留来源变体；eligible 但 unmatchable 的参考进入遗漏清单；显式 contract 类型/别名；validator 从原始输入重建检索记录和匹配，不信任结果自报索引 |
| `challenge-9e7302fd` 方法与统计审查 | [statcheck](https://github.com/MicheleNuijten/statcheck)、[effectcheck](https://github.com/cran/effectcheck) | 将 p 值与局部统计上下文配对；一致性检查保持保守并披露假设 | Outcome A 不再替 Outcome B 补效应量、CI 或假设；识别 90%/95%/99% CI；同一局部估计的 95% CI 排除 0 而精确 `p>0.05` 时给出 medium 复核；新增样本量依据与变量定义 facet；不重算 p 值 |
| `challenge-da62e8d4` 论文数值方法复现 | [pytest-regressions](https://github.com/ESSS/pytest-regressions)、[releasing-research-code](https://github.com/paperswithcode/releasing-research-code) | 固定 expected numeric data；记录精确命令、参数、环境与依赖 | 实现 CSV 参考值；修复 absolute/relative 容差和 `rmse` 对 `train_rmse` 的歧义误取；保留候选级参考、timeout/env；隔离复用目录；失败进程即使打印目标值也不能 pass；validator 独立重算误差 |
| `challenge-1e85736f` 最新文献发现与追踪 | [PyAlex](https://github.com/J535D165/pyalex)、[OpenAlex 过滤器](https://help.openalex.org/api/filtering/)、[ASReview Datatools](https://github.com/asreview/asreview-datatools) | 区分 publication/entry/update 日期；标识符优先的保守去重 | 晚入库旧文献需同时满足发表和入库条件；`updated_at` 不再冒充入库；显式版本关系只在唯一目标时连接；DOI/arXiv/PMID 冲突禁止标题 fallback 合并；区分 current 缺失与显式空快照；保存原始日期和来源证据 |
| `challenge-b54a152b` 讨论起草中的防御表达预防 | [proselint](https://github.com/amperser/proselint)、[write-good](https://github.com/btford/write-good) | 具体规则、精确 span、可禁用的检查及 whitelist 例外；规则命中不等于自动删除 | 在 Agent 草稿进入交付前做逐句来源、规则和章节检查；不合格稿阻断并保留安全基线；未核实记录/提纲不进入证据池；保留真实资源限制和具体研究建议；修复中英文混合句清理与数字/引用保护 |
| `challenge-7817b701` 边界识别与任务切换 | [Rasa Forms](https://github.com/RasaHQ/rasa/blob/3.6.x/docs/docs/forms.mdx)、[Azure Conversational Agent Accelerator](https://github.com/Azure-Samples/Azure-Language-OpenAI-Conversational-Agent-Accelerator) | 显式 slot/state；意图与实体路由；信息不足时受控回退 | 每个交付件分别识别 action/object/version/scope/purpose；拆分忠实翻译与投稿清稿；修正 original/revised 选择；支持 P02、第二句/段和末句/段；范围不存在时不再退化为全文；SKILL 要求路由后真实交付译文、照录、判断或授权改稿 |
| `challenge-c050aaed` 文献注释组织与检索 | [Zotero ReaderSelectionAPI](https://github.com/zotero/zotero/pull/3341)、[Pyzotero](https://github.com/urschrei/pyzotero) | 分离 pageLabel/position/sortIndex/text；解析 API 的 `item.data`、稳定 key 和标签对象 | 支持 Zotero 字段别名、原始 quote/note 保真和正文逐字核对；缺页/空内容不自动去重；重复 document 冲突留痕；主题边保留共现/Jaccard 依据；精确短语加权、多标签 AND、稳定查询 ID 和完整空状态产物 |
| `challenge-cf1995b5` 实验方案生成与修订 | [BayBE](https://github.com/emdgroup/baybe)、[Opentrons](https://github.com/Opentrons/opentrons) | 参数—目标—约束及测量反馈闭环；协议步骤结构校验和离线模拟 | 新增 design ledger、feedback loop、revision log 和 preflight；隔离不完整、单位错误、越域或 QC 失败测量；无理由/证据的修订被拒绝；检测重复步骤、未知依赖和环；可选 Opentrons 模拟不可用时不声称通过 |
| `challenge-0000dcf9` 局部修图与版本保护 | [SVG-Edit sanitize](https://github.com/SVG-Edit/svgedit/blob/master/packages/svgcanvas/core/sanitize.js)、[SVGO](https://github.com/svg/svgo)、[ODiff](https://github.com/dmtrKovalenko/odiff) | 属性白名单和本地 IRI；真实差异图、变化像素数和布局差异语义 | 新增 before.png、BEFORE/AFTER/DIFF 三联图、pixel_diff.png 和 comparison.json；独立重算 RGBA 差异；扩展安全的 presentation/几何/transform 属性；修复 inline style 导致圆形填色未实际渲染的问题；不同尺寸不缩放伪造 diff |

## 主流程独立复核

以下结果由协调主流程在子任务完成后重新执行，不是只引用子任务报告：

- 10/10 `scripts/selftest.py`：`SELF-TEST PASS`。
- 10/10 合成端到端案例完成；10/10 独立 validator：`ok=true`、0 errors、0 warnings。
- 原有关键演示保持：覆盖率 `3/7 → 7/7`；统计 mini 为 7 issues，clean RCT 保持 0 issues；防御性表达 mini 为 7 spans 且必要限制 1/1 保留。
- 实验方案新增 65 项断言通过；Opentrons 未安装，只验证了诚实的 `unavailable` 路径，未执行真实协议模拟。
- G03 实际生成并打开检查了三联对照图；本次合成两轮编辑的精确差异为 25,924 像素，bbox 为 `[332, 277, 860, 636]`。
- 10 个包均满足 UTF-8 文本、文件数和大小限制；无 `.pyc`、无符号链接、无凭据命中。

合成结果证明实现和边界规则可复现，不证明正式隐藏案例提分或人工获奖评审结果。

## 本轮提交

| 作品 | 提交前最佳分 | 新 attempt | 本轮序号 |
|---|---:|---:|---:|
| `challenge-44dab433` | 81.8 | `159839` | 第 5 次，配额已用完 |
| `challenge-0467f5db` | 80.0 | `159840` | 第 5 次，配额已用完 |
| `challenge-9e7302fd` | 85.0 | `159841` | 第 5 次，配额已用完 |
| `challenge-da62e8d4` | 70.6667 | `159842` | 第 3 次 |
| `challenge-1e85736f` | 75.6667 | `159844` | 第 3 次 |
| `challenge-b54a152b` | 75.3333 | `159845` | 第 3 次 |
| `challenge-7817b701` | 75.3333 | `159846` | 第 3 次 |
| `challenge-c050aaed` | 66.6667 | `159847` | 第 3 次 |
| `challenge-cf1995b5` | 80.6667 | `159848` | 第 3 次 |
| `challenge-0000dcf9` | 97.0 | `159849` | 第 4 次 |

提交后初始状态：`159839` 与 `159845` 为 evaluating，其余为 queued；这些状态都不是分数。历史最佳 attempt 保留，后续较低分不应被描述为优化收益。

## 保留的明确边界

- 统计审查只做原报告数值的保守一致性检查，不代替原始数据重分析。
- 文献时间语义仍依赖来源是否提供真实 entry/index 日期；只有 `updated_at` 时不能推断入库时间。
- 实验方案未隐式调用 BayBE 推荐器，也未把模拟或计划写成已执行实验。
- G03 的 `replace_with` 仍保守拒绝；未增加生图模型、任意外部素材替换或复杂语义重绘能力。
- 参考项目用于设计对照，不构成对本包科学正确性或平台得分的背书。
