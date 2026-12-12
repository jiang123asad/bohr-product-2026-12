# SUBMISSION — 引文与事实核查：每条结论都要有原文出处

作品：`citation-fact-check`（challenge-cbe96f01，Bohr Product 2026-12，Academic review 赛道）。

## 好任务

引文核查的常见失败不是“没查”，而是查得看起来像：引用编号能对上，但支撑句来自标题或
印象；结论说“显著提高”，原文其实是“无显著变化”；参考文献列表里有重复、撤稿或从未被引用
的条目，却没人指出；找不到支撑时写成“基本一致”，把不确定伪装成通过。

这个任务值得做，因为核查的价值在于可复核的对应关系：哪条 claim、引了哪篇、原文哪一句、
在什么位置、是支持、部分支持、矛盾、未找到还是无法核验。Skill 要求 support 必须有逐字
passage 和 locator，标题永远不能作为支撑；撤稿、悬空引用、未引用和重复条目单独报告。没有
支撑就写 `not_found`，不升级成“矛盾”，也不降级成“基本支持”。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 解析 manuscript 的 citations（`[1]`、`[1,3]`、`[@key]`、`(Author, 2020)`）；
   - 解析 references 的 index/id/abstract/fulltext/path/retracted；
   - 对每条 claim × 每个引用，在被引文献中切段、切句，计算词项覆盖，优先数字匹配；
   - 按 outcome 与 direction 判断：不同 outcome → `not_found/outcome_mismatch`；
     方向相反 → `contradicted/direction_conflict`；数字冲突 → `contradicted/numeric_conflict`；
     全称断言超出单篇证据 → `partially_supported/scope_overreach`；
   - `supported` 必须有逐字 quote 与 locator；标题-only 文献只能 `unverifiable`；
   - 输出 dangling / uncited / duplicate / retracted 完整性报告。
2. 阅读 `citation_report.md` 的逐条 quote 与 locator；核对 `claims.csv` 的 status/reason；
   检查 `summary.json.integrity`。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立重读参考文献，验证 quote 逐字
   存在、basis 与 text_type 一致、数字 marker 指向正确 index、完整性计数可重算。

### 关键设计

- **标题不算证据**：`text_type=title_only` 的文献一律 `unverifiable/no_text_available`；
  摘要级支持允许，但标 `basis: abstract`，与全文支持区分。
- **逐字 quote + 真 locator**：`supported`/`partially_supported`/`contradicted` 必须给出
  原文句子与 `R1#p1/§Results/¶1/s1` 形式的位置；validator 重新切句核对。
- **五种状态，不合并**：`supported`、`partially_supported`、`contradicted`、`not_found`、
  `unverifiable`；`not_found` 明确表示“在该来源中未找到支撑”，不是“结论为假”。
- **outcome 先于方向**：claim 说 SOC、原文说 DOC 淋溶 → `not_found/outcome_mismatch`，
  不误判为“矛盾”；同 outcome 方向相反才 `contradicted`。
- **数字冲突单列**：claim 的 18% 与原文 12% 在同 outcome 下 → `contradicted/numeric_conflict`；
  数字相同则提高匹配分。
- **全称断言降级**：claim 含 all/always/universal，而证据来自单篇/摘要 → `partially_supported`
  并标 `scope_overreach`。
- **完整性四项**：dangling citation、uncited reference、duplicate group、retracted
  reference 全部报告；重复与撤稿不静默删除。
- **无置信度伪装**：状态是分类结论，`coverage`、`basis`、`reason` 是依据；不编造概率。

### 适用条件

适用于“给定 manuscript + 有限参考文献（摘要/全文/仅标题）+ 需要逐条引文支持核查与列表
完整性审计”的学术审稿、编辑核查、fact-check。不适用于实时检索缺失引用、抄袭/图像核查、
统计复核或对原研究质量的整体评价。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 规模 | 8 条 claim、8 个引用、8 篇参考文献 |
| 状态分布 | supported 2、partially_supported 1、contradicted 1、not_found 1、unverifiable 3 |
| K1（18% 提高） | R1 全文逐字支持，coverage 1.0 |
| K2（consistently 提高） | R2 报告 no significant change → contradicted |
| K3（meta 分析 12%） | R3 摘要逐字支持，`basis: abstract` |
| K4（20%，all soils） | R4 仅标题 → unverifiable |
| K5（降低 SOC） | R5 只报告 DOC 淋溶 → not_found/outcome_mismatch |
| K6（well established） | [6] 无对应文献 → dangling / unverifiable |
| K7（universal） | R7 已撤稿 → unverifiable/retracted_reference |
| K8（all soil types） | R1 单词试验 → partially_supported/scope_overreach |
| 完整性 | 1 dangling、2 uncited（R6/R1b）、1 duplicate DOI group、1 retracted |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | 每条 claim 的 status/ref_id 完全一致 |
| 无引用 manuscript | `status: empty` |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `reviewer_notes` 保留并列入 `unmapped` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 常根据标题/摘要大意判断“引用支持”，并把找不到支撑写成“基本一致”；本 Skill
要求逐字 passage，标题-only 直接 unverifiable。基础 Agent 也容易把不同 outcome（SOC vs
DOC）误判为矛盾，或忽略撤稿/重复/未引用条目；本 Skill 先判 outcome、再判 direction，
并把完整性四项单列。以上差异在合成例上可复现，正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，仅标准库；PDF 可选 `pypdf`）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/fixtures/`、`examples/expected.md`（合成）
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/review/challenge-cbe96f01
