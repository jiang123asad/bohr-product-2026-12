# SUBMISSION — 文献与资料自动分类、命名与去重

作品：`research-material-classifier-namer`（challenge-666fefb0，Bohr Product 2026-12，Library 赛道）。

## 好任务

科研资料库里的“分类”往往停留在聊天建议：给出几个标签，却不落到可执行的命名和目录方案；
按标题关键词猜类型，元数据缺失时补出看似合理的作者/年份；遇到同名文件直接覆盖，预印本与
正式版被算成两篇，或者反过来把两个不同研究合并。真正难的不是列出类别，而是让每一条归属
都能回到原文或元数据、让命名可重复、让去重和版本关系不丢 provenance。

这个任务值得做，因为整理结果会长期影响检索、引用和交接。一个可复核的方案必须同时满足：
类别来自有文档的 taxonomy 而不是临时发挥；文件名只由元数据确定，缺字段时显式降级；重复
与版本按内容哈希、标识符和保守的标题/作者/年份规则判断；所有改名建议都留在 map 里，原件
不动。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 解析 records 与真实文件；解析/覆盖 taxonomy；逐条分类（type/topic/status），
     生成确定性文件名，做 union-find 去重与 canonical 选择；输出分类表、rename map、
     重复表和可读报告。
2. 阅读 `review.md` 的 `unresolved_items`；对歧义记录写
   `/app/work/judgments.json`（仅允许改 type/status/topic，且必须在 taxonomy 内），
   再运行 `--stage finalize --judgments ...`。
3. `python /skills/weekly-skill/scripts/validate.py ...` 独立复核覆盖、词表、名称唯一性、
   rename map 双射、重复组语义和计数。

### 关键设计

- **三层 taxonomy**：type（article/preprint/review/conference/thesis/dataset/
  supplement/protocol/code/presentation/note/unknown）、status（published/preprint/
  in_press/draft/unknown）、topic（案例可覆盖）。每条分类都带 `rule` 与 `locator`；
  `unknown`/`unclassified` 是合法结果，不硬猜。
- **多标签主题**：标题命中权重 2、摘要/关键词权重 1；阈值 2；最高分 50% 以上的主题最多
  保留 3 个，按分数和 taxonomy 顺序打破平局；`review` 类型把 reviews 提为主主题。
- **确定性命名**：模板 `{year}_{first_author}_{short_title}`；缺年份 `undated`、缺作者
  `anon`、缺标题 `untitled`；作者支持 `Last, First`、`First Last`、中文姓名；标题取前
  8 个实词或中文标题；非法字符清理；冲突追加 record id；重复成员追加 `-dup-<id>`。
- **分层去重**：SHA-256 > DOI/arXiv/PMID > 标题相似度 + 第一作者 + 年份（阈值 0.92，
  缺作者时 0.97；近同标题 0.985 作为低置信补充）。union-find 保证传递闭包；canonical
  优先 published、再按元数据完整度、再按输入顺序；非 canonical 的 `duplicate_of` 永远
  指向 canonical，不指向中间节点。
- **rename map 是计划**：`rename_map.csv` 覆盖每条记录，含 old_path、new_name、action、
  collision、reason；Skill 不移动、不改名、不删除原件。
- **可核验输出**：`taxonomy.json` 保存实际生效词表；`classification.csv` 每行含类型、
  状态、主题、置信度、名称与重复关系；`result.json` 原样保留 `output_contract`。

### 适用条件

适用于“有限 records/文件批次 + 分类、命名、去重、版本区分”的整理任务。不适用于实时
DOI/PubMed 查询、撤稿核验、论文内容判断，或直接把改名应用到用户目录。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 记录覆盖 | 10/10 条分类，10 条 rename map |
| 类型分布 | article 4、dataset 1、note 1、preprint 1、review 1、supplement 1、unknown 1 |
| 主题 | soil-carbon 9、machine-learning 6、reviews 1、unclassified 1 |
| 重复组 | 1 组（`R001/R002/R003/R010`），canonical `R001` |
| 版本角色 | `R002=preprint_version`、`R003=duplicate`、`R010=exact_duplicate` |
| 命名唯一性 | 10 个名称全部唯一；2 个冲突按 record id/dup 后缀解决 |
| 缺字段降级 | 无标题数据集命名 `undated_anon_untitled.csv`；无年份记录用 `undated` |
| 中文支持 | `R006` 名称保留 `陈林`，主题命中 soil-carbon |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | 名称、重复组、canonical 完全一致 |
| Agent 判断覆盖 | `R006` 由 unknown 改为 note 后通过校验 |
| 空输入 | `status: empty`，不补造记录 |
| 缺失 case | `status: error`，退出码 2 |
| Contract | `reviewer_notes` 原样保留并列入 `unmapped` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 容易把预印本和正式版算成两篇，或按标题相似度把两个不同研究合并；本 Skill 用
标识符优先、作者/年份约束和 union-find 处理这两种错误。基础 Agent 也可能在缺年份时用
当前年份补齐；本 Skill 使用 `undated` 并在 `missing` 中登记。以上差异在合成例上可复现，
正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，仅标准库）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 词表：`assets/taxonomy.json`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/fixtures/files/`、`examples/expected.md`（合成）
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/library/challenge-666fefb0
