# SUBMISSION — 科研知识库问答（逐句来源回链）

作品：`source-linked-library-qa`（challenge-80dd5ddc，Bohr Product 2026-12，Library 赛道）。

## 好任务

科研知识库问答最危险的失败不是答错，而是“答得很顺、引用对不上”。读者看到一句结论，却无法
确认它出自哪份资料、哪个版本、哪一页哪一段；知识库里明明没有依据，Agent 却用常识补全；
两份材料互相矛盾，回答只挑一份。对于需要进入论文、报告或交接文档的问答，这种不可回链的
答案比“不知道”更有害。

这个任务值得做，因为可信问答必须把“答案”和“证据”绑在同一句上：每个论断有 source_id
和可解析的 locator，引用是原文逐字片段，缺证据时明确说 not_in_library，冲突时两份都列出
而不是替读者裁决。Skill 把这些约束固化成可复跑的检索、抽取、校验流程。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 解析 `documents[]` 或 `/input` 下的真实文件；按页码/章节/段落/句子切块并生成 locator；
     按 version 分组、默认只检索最新版；词法检索 + 覆盖率门槛；抽取式回答；检测冲突；
     写 `answers.md`、`evidence.csv`、`index.json` 和完整 `result.json`。
2. 阅读 `answers.md`。如需改写答案，写 `/app/work/answers.json`，每句给出 text、source_id、
   locator、quote；`run.py` 会逐句复核 quote 是否原文、locator 是否真实存在，任何一句失败
   就整条拒绝并保留 baseline。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立重切文档、解析每个 locator、
   复核逐字引用、evidence.csv 与答案句一致、not_in_library 无引用。

### 关键设计

- **块级 locator**：`<doc_id>#p<page>/§<section>/¶<paragraph>/s<sentence>`。页标记、
  Markdown/数字标题、空行段落、句子边界共同决定块；validator 重新切块解析，而不是只做
  字符串匹配。
- **版本感知**：同一 `document_id` 的多个 version 按数字排序，默认只检索 latest；问题中出现
  `v1`/`version 1` 时只查该版本，并在 `version_note` 中说明引用的是旧版。
- **只答库内**：答案句就是原文句；`answer` 用 `[source_id locator] quote` 拼接。最佳覆盖率
  低于 0.45，或覆盖率不足 0.75 且只命中一个词，就输出 `not_in_library`，列出缺失词与最近
  文档，不猜。
- **冲突不裁决**：不同来源、词项重叠 ≥ 0.25，且极性相反或数字集合不同，则两份原文都保留，
  生成 `CF###`，`resolution: unresolved`，置信度降到 0.35，不按标题/时间/引用数选边。
- **Agent 答案门禁**：只允许引用已索引 source；locator 必须解析到真实块；quote 必须逐字
  存在于该块；否则整条拒绝并写入 uncertainty。这防止预制答案绕过证据。
- **诚实状态**：有 not_in_library、冲突或不可读文档时 `status: partial`；不把“库内没有”
  写成“世界上不存在”。

### 适用条件

适用于“有限文档库 + 问题列表 + 需要逐句引用”的问答、证据回链和版本敏感检索。不适用于
开放域问答、实时检索、整库综述或判断冲突双方谁更科学。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 问题覆盖 | 6/6，逐题回答 |
| 可回答 | 5 题，全部带 source_id + locator + 逐字 quote |
| not_in_library | Q4（施氮量）正确标记，缺失词 application/nitrogen/optimal/rate |
| 版本选择 | Q1 用 `protocol_v2`（16 jars），未引用被替代的 v1；Q5 显式 v1 → `protocol_v1`（12 jars） |
| 冲突 | Q2 同时引用 `results`（32%, p=0.03）与 `summary`（no significant, p=0.21），`CF001` unresolved |
| 中文/英文文档 | 均可切块与检索；locator 保留章节 slug |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | 答案句与 locator 完全一致 |
| Agent 答案 | 合法抽取被接受并标 `judged_by: agent`；伪造 quote 被拒绝，baseline 保留 |
| 空问题列表 | `status: partial`，建索引但不声称问答 |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `reviewer_notes` 保留并列入 `unmapped` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 容易把“检索到相关段落”当成“回答了这个具体问题”，并在知识库没有依据时用常识
补全；本 Skill 用覆盖率门槛和 not_in_library 明确拒绝。基础 Agent 也常忽略文档版本，用
旧 protocol 的数字回答“当前 protocol”；本 Skill 默认只检索 latest，并在显式版本问题时
披露旧版。以上差异在合成例上可复现，正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，仅标准库；PDF 可选 `pypdf`）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/fixtures/library/`、`examples/expected.md`（合成）
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/library/challenge-80dd5ddc
