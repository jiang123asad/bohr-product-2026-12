# SUBMISSION — 多数据库联合检索（challenge-5c918ff0）

作品：`federated-search-merge` Skill（Bohr Product 2026-12，search track）。

## 好任务

同一个科研问题往往要查 Crossref、PubMed、OpenAlex、arXiv 等多个库。真实痛点不是
"有没有发出请求"，而是拿回来的几份 JSON 字段口径不同、同一篇论文以不同标识符出现、
年份和期刊写法互相冲突，最后既说不清一共有多少篇不同论文，也说不清某个字段到底来自
哪个库。更危险的是某个库超时或 403 时，结果看起来仍然"完整"，缺口被静默吞掉。

这个任务值得做，因为联合检索的交付物必须同时满足三件事：**身份可靠**（重复判定可解释、
不误并不同论文）、**字段可回溯**（每个选中值能回到库、字段、原始值和查询）、**缺口可见**
（失败库、缺失字段、单库文献不被平均掉）。这三点决定了后续筛选和综述能不能被复核。

## 好作品

### 怎么用

```bash
# Installed path: /skills/weekly-skill
python "/skills/weekly-skill/scripts/run.py" --input /input/case.json --task /input/task.md --out /app/output
python "/skills/weekly-skill/scripts/validate.py" --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
```

一次 `run.py` 就写出完整 `result.json`、`merged_records.csv`、`coverage_matrix.csv`
和 `review.md`。`validate.py` 独立重读输入，检查记录覆盖、来源状态、计数、DOI 可追溯性、
provenance 字段、contract 原样保留以及 artifact/source 哈希；结构错误退出码为 1。

### 关键流程

1. **适配输入**：识别 `databases`/`sources`/`responses`/`results_by_source` 等容器，
   也支持 dict-of-blocks、单 block、嵌套 `response.results`、dict-of-record 和带
   `source` 字段的扁平列表。字段名走别名表，缺失保持缺失。
2. **归一化**：标题 NFKC + 去标点/预印本标记，DOI 去 resolver 前缀，arXiv 去版本号，
   PMID 取数字，年份从日期串解析，作者拆 `;`/`and`/对象列表，类型映射到受控词表。
3. **去重**：DOI/PMID/arXiv 精确匹配；标题相似度（SequenceMatcher 与 token Jaccard
   取大）≥0.92 + 第一作者姓氏一致 + 年份差 ≤2 才模糊合并；不同 PMID 强制不合并。
   每个合并对都有 rule、signals、confidence、rationale；相似但未合并的对进入
   `near_miss_pairs`，不静默丢弃。
4. **合并与冲突**：所有观测值保留在 `field_provenance`；按"有效性 → 正式版优先 →
   完整度 → 多数 → 来源优先级 → 输入顺序"选值。高严重度冲突（DOI/年份/PMID/arXiv）
   标 `needs_review` 并把总状态降为 `partial`。
5. **覆盖与失败**：每个来源一行 `source_status`；失败来源同时进入
   `coverage_matrix.failed_sources`、`missing`、`uncertainty`。矩阵区分
   `coverage_ratio_all_sources`（含失败库，诚实分母）和 active 比例，并列出
   `single_source_works`（只在单库出现的文献）。

### 适用条件

适用于"已有一批多库响应，需要合并成一份可复核记录集"的场景。不适用于实时检索、
限流重试、相关性筛选、全文阅读或专利族分析。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数，也不声称相对基础 Agent 的分数增益。**
平台会用固定案例与白板生成对照；本提交不冒充该对照。

已实际完成的本地合成自测（`scripts/selftest.py`，明确标注
`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 | `SELF-TEST PASS` |
| 5 个来源 / 6 条记录 | 合并为 4 个 unique works，2 条重复记录被合并 |
| DOI 精确重复 | `cr-1` + `pm-4` 合并，DOI 取 Crossref，venue 按字段优先级取完整刊名 |
| 模糊重复 | `cr-3` + `oa-6` 按标题+第一作者+年份差 1 合并 |
| 年份冲突 | 2023 vs 2022 进入 `conflicts`，selected=2023，`needs_review=true` |
| 失败来源 | `arxiv=timeout`、`semantic_scholar=permission_denied` 均保留在 source status / missing / uncertainty |
| 覆盖矩阵 | title 字段：crossref/pubmed/openalex 有，arxiv/semantic_scholar 无；all-source ratio 0.6，active ratio 1.0 |
| 单库文献 | 2 个 work 只在一个库出现，列入 `single_source_works` |
| 独立校验 | `validate.py` → `ok: true`，0 errors，0 warnings |
| 重复运行 | 两次运行的 work 顺序、成员、DOI 完全一致 |
| 扁平输入 | 带 `source` 字段的 records 正确分组为 `db_a`/`db_b` |
| 空输入 | `status: empty`，不补造记录 |
| 缺失输入 | `status: error`，写明路径，不补造记录 |
| 中文/UTF-8 | 标题归一化与 JSON 输出均为 UTF-8 |

这些是工程可复现结果，不是平台评分。正式对照应由平台按题面生成。

## 文件与复现

- `SKILL.md`：用途、输入输出、工作流、判定规则、失败处理、限制
- `scripts/run.py`：合并引擎（Python 3.10+，仅标准库）
- `scripts/validate.py`：独立结构校验
- `scripts/selftest.py`：合成端到端测试
- `references/method.md`、`output-contract.md`、`failure-modes.md`
- `examples/mini_case.json`、`expected.md`（合成，明确标注）

版本 1.0.0。不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/search/challenge-5c918ff0
