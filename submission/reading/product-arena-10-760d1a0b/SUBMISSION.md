# SUBMISSION — 两篇论文的证据绑定知识图谱

作品：`two-paper-evidence-graph` Skill（`product-arena-10-760d1a0b`，Bohr Product 2026-12，Reading 15）。

## 好任务

文献知识图谱的失败通常不是“图画不出来”，而是：

- 把同一篇论文的 JSON 和 Markdown 当两篇，制造虚假的跨篇证据；
- 根 DOI/title/authors 被复制到第二篇，来源链从第一步就错；
- 把自建页面 1 当作原 PDF 第 1 页；
- 同一缩写在不同论文里展开不同，却被强行合并；
- 相同通用方法/材料术语被当成同一物理样品/模型实例/数据集/条件；
- 只有共现，没有原文证据，却画出一条“关系”；
- 查询是编的，或者没有实际执行结果。

本任务值得做，因为图谱的价值在于“每条边回得去原文”。一个可复核的图谱必须：每篇论文
独立 source_id；每个实质节点/边有 JATS paragraph_id 与原文短引；page 明确为 null；
合并有依据、不合并有理由；至少 3 个查询真实执行并附证据。

## 好作品

### 用法

```bash
python /skills/weekly-skill/scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python /skills/weekly-skill/scripts/validate.py --input /input --result /app/output/result.json
```

### 关键设计

- **两篇独立论文**：读取 `corpus-manifest.json` 的 per-paper DOI/title/authors/
  license/hash；`material.json` / `primary-material.json` / `secondary-material.json`
  按 `source_id` 匹配，绝不把根元数据复制给第二篇。
- **JATS 段落、无 PDF 页码**：保留 `paragraph_id`；`page` 恒为 `null`，并写
  `page_note`；自建 id 标 `synthetic_paragraph_id`，不冒充原 PDF 页。
- **实体/边逐句绑定**：paper、researcher、material、method、task、metric、
  condition、conclusion；直接边只来自同一句共现；每条边带 source_id、
  paragraph_id、quote、char_span、`evidence_strength: direct`、`inferred: false`。
- **概念 vs 实例**：节点 id 含 source（`material:paper-1:...`），concept_id 跨篇
  共享；跨篇 `same_concept` 只放在 `inferred_edges`，并注明“不是同一
  sample/model/dataset/condition”。
- **别名/合并**：完全相同规范化标签 → `merged_concept`；同缩写同展开 →
  `merged_alias`；同缩写不同展开（AC: activated carbon vs aerogel carbon）→
  `do_not_merge` 冲突；每个决定有 basis/confidence。
- **查询真实执行**：材料、方法/指标、跨篇共享概念、结果方向、同指标方向冲突，共 5 个
  in-memory 查询；每条 `executed: true`，带结果与证据；无结果写 `unresolved`。
- **缺失保留**：无图像像素、补充附件、底层临床/实验数据 → 不推断；行内公式线性化 →
  用 `secondary-publisher.xml` 核对；代词无先行词 → `unresolved_coref`，不强行连边。
- **状态诚实**：单篇/无节点/无直接边 → partial；两篇+节点+边+≥3 查询 → ok；ok 不
  表示两篇结论一致。

### 适用条件

适用于两篇独立论文、有 `corpus-manifest` 与段落索引的图谱构建/查询任务。不适用于
PDF 页码级定位、图像/补充材料挖掘、全本体构建、跨库实体消歧或需要图数据库/Cypher 的
场景。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例与白板对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 两篇合成论文 | 独立 DOI/title/authors；JATS `p-001`/`p-002` |
| 节点 | 21（paper/researcher/material/method/task/metric/condition/conclusion） |
| 直接边 | 20（studies/uses_method/measures/has_condition/reports/reported_as/authored） |
| 推断边 | 2 条跨篇 `same_concept`，与直接边分开 |
| 共享概念 | removal efficiency；明确“不是同一样品/条件” |
| AC 冲突 | paper-1 activated carbon vs paper-2 aerogel carbon → do-not-merge |
| 查询 | 5 个全部 executed，q1–q5 均有结果/证据 |
| 页码 | 所有节点/边 `page: null`，无伪造 PDF 页 |
| 单篇分支 | `status: partial` |
| 空输入 | `status: partial`（无材料），不编造节点 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| `output_contract` | 原样保留，`graph/queries/aliases/merge_log` 可识别键填充 |
| 示例 mini case | 2 篇、21 节点、20 边、2 推断、4 do-not-merge、5 查询、ok、0 errors |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 往往能列出实体，但容易：把两篇来源混成一个根元数据、把共现当关系、把
同缩写强行合并、把相同方法名当同一样品、查询结果没有证据、把自建页当 PDF 页。本 Skill
把 per-paper source、逐句证据、概念/实例分层、do-not-merge 记录和真实查询执行变成
结构约束与校验。差异在合成例上可复现；正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`corpus-manifest.json`、`material.json`、`expected.md`
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/product-arena-10-760d1a0b
