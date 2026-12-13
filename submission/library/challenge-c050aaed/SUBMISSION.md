# SUBMISSION — 阅读批注整理、标签归一与检索

作品：`annotation-index-retriever`（challenge-c050aaed，Bohr Product 2026-12，Library 赛道）。

## 好任务

批注的价值不在“抽出了多少条”，而在“半年后还能不能回到原文那一页”。真实导出里常见：
同一篇论文被重复下载，批注被拆到两个副本；同一段话既有高亮又有页边批注，合并后阅读意图
丢失；标签一会儿 `ML`、一会儿 `machine learning`、一会儿中文；扫描件或手工导入的记录没有
页码；检索只能按关键词重合，连“这条批注为什么相关”都说不清。

这个任务值得做，因为批注是科研判断的原始痕迹。可复核的整理必须做到：页码/段落/坐标锚点
逐条保留，缺失锚点明确标出；标签归一有可见词表；重复按“文档副本 + 页 + 类型 + 文本”判断，
不跨页、不跨类型误并；检索结果能回到具体批注与页码，并能说明命中原因。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 读取内联 annotations 或 `annotations.json`/`.csv`；按 SHA-256 归并重复下载副本；
     解析页码/段落/bbox；归一标签与类型；去重；建立 tag/text/concept/page 索引；
     执行查询并输出带 locator 的命中或 `no_match`。
2. 阅读 `retrieval.md`，核对 `duplicate_groups`、`page_missing`、`queries[].no_match` 与
   `tag-map.csv`。同义词表在 `assets/tag-synonyms.json`，可按项目覆盖后重跑。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立复核批注覆盖、页码 locator、
   标签规范、重复组语义、索引一致性与查询命中锚点。

### 关键设计

- **页码锚点优先**：`locator = <doc>#p<page>/a<id>`；缺页码时 `page: null`、
  `anchor_status: unlocated`、`flags: ["page_missing"]`，绝不按正文猜页码。兼容 Zotero
  `pageLabel`、零基 `pageIndex`、`position` 与 `sortIndex`，显示页和物理位置分别保存。
- **原文证据不丢失**：`quote_original`/`note_original` 保留导出原字符串；若能读取文献正文，
  另存实际匹配的 `evidence.source_excerpt`。仅允许大小写/空白差异，找不到或页码冲突会标记，
  不用相似句子冒充原文。
- **副本 vs 版本**：SHA-256 相同的文档视为同一物理副本，批注归一到 canonical copy；
  同一 `document_id` 的重复声明不静默覆盖：保留最后声明，并在 `document_conflicts` 记录被覆盖/
  保留的元数据和恢复方法；不同版本应使用独立 id（如 `paper1_v2`），不按标题相似度合并。
- **标签归一**：兼容字符串和 Zotero `{"tag": ...}` 对象；NFKC → 小写 → 空格/下划线转
  连字符 → 去噪 → 完整形式同义词查找 → 必要时再单数化（避免 `statistics` 被误截断）。
  `ML`/`machine learning`/`机器学习` → `machine-learning`；`统计` → `statistics`。
  每个 raw tag 都保留在 `tag-map.csv`。
- **保守去重**：必须同 canonical 文档副本、同非空页码、同类型且内容非空，且 quote hash
  相同（无 quote 时 note hash 相同）或文本相似度 ≥ 0.97。缺页/空内容记录绝不互并；
  高亮与页边批注即使同一句也不合并；跨页绝不合并。
- **可解释索引**：`by_tag`、`by_document`、`by_page`、`by_type`、`tokens`、`concepts`；
  concept 是标签共现的连通分量（Jaccard ≥ 0.34），标签取最高频，并在 `relation_basis`
  逐边保留共现次数和 Jaccard，明确声明不是本体。
- **检索有理由**：tag 精确 3 分、部分 1.5；concept 2.5；text 按覆盖率与命中词数计分，
  连续精确短语再加 1.5，避免“同词但散落”与原文证据同分；多标签过滤采用 AND。
  无 id 查询稳定编号为 Q001/Q002…；命中带 `match_reason`、原始 page/locator 与原文证据；
  无结果输出 `no_match`，不返回“最接近”的假证据。
- **重复不删除**：重复批注保留 id 与 `duplicate_of`，只是不进索引/不参与检索。
- **完整空状态**：即使没有批注，也输出全部六个工件；给定查询保留为带原因的 `no_match`，
  不让“未运行/无输入”看起来像缺失结果。

### 适用条件

适用于“已有批注导出（JSON/CSV）+ 需要整理、去重、标签归一、按主题/标签/文本/页码检索”的
场景。不适用于从 PDF 原始注释对象抽取、论文内容判断、文献检索或综述写作。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 批注覆盖 | 10/10 |
| 重复下载归并 | `A002 -> A001`（paper1_copy 与 paper1 同 SHA-256） |
| 同页同文去重 | `A007 -> A006`（相同 note） |
| 跨类型保护 | A003 高亮与 A004 页边批注同句但不合并 |
| 版本保护 | A009 保持 `paper1_v2` p2，不与 v1 的 A001 合并 |
| 文档冲突 | 重复 document_id 明确标 `partial`，保留 overridden/kept 元数据与修复方法，并通过校验 |
| 缺页码 | A008 `page: null`、`page_missing`，未伪造页码 |
| 标签归一 | `Soil Carbon`/`ML` → `soil-carbon`/`machine-learning`；`统计` → `statistics` |
| 主题关联依据 | 每个 concept 均带标签对、共现次数和 Jaccard，独立校验拒绝无依据主题 |
| 检索 | Q1 tag→A001/A003；Q2 text→A003/A004；Q3 concept→A001/A003；Q5 page 4→A005/A006 |
| no_match | Q4 返回空命中与原因，不编造结果 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | 命中顺序与 locator 完全一致 |
| CSV 输入 | 10 条批注、2 个重复组，与 JSON 输入等价 |
| Zotero/Pyzotero 合成回归 | `data` 解包、key、tag 对象、position/sortIndex 与原字符串均保留 |
| 安全去重回归 | 两条同文缺页批注不合并；两条空内容批注不合并；near-text 组通过独立校验 |
| 证据定位回归 | 实际 source excerpt 与页内原文匹配；罗马页签 `ii` 与 pageIndex→2 分开保存；不可读 PDF 标 `source_unavailable`，不误报原文不匹配 |
| 检索回归 | 精确短语排在散落同词之前；多标签 AND 仅返回完全满足项；无 id 查询为 Q001/Q002 |
| 空输入 | `status: empty`，六个工件齐全，查询保留为 `no_match`，独立校验通过 |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `reviewer_notes` 保留并列入 `unmapped` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 容易把同一篇论文的重复下载当成两份文献，导致批注被拆散；也可能把“同一句上的
高亮和批注”合并，丢掉阅读意图。本 Skill 用 SHA-256 归并副本、用类型参与身份判断来避免这
两类错误。另一个差异是缺页码时基础 Agent 往往默认第 1 页；本 Skill 标 `unlocated` 并拒绝
伪造锚点。以上差异在合成例上可复现，正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，标准库即可；环境已有 `pypdf` 时可辅助核对 PDF 正文）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 词表：`assets/tag-synonyms.json`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/fixtures/`、`examples/expected.md`（合成）
- 版本：1.1.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/library/challenge-c050aaed
