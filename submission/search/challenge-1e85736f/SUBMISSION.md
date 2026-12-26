# SUBMISSION — 最新文献发现与追踪（challenge-1e85736f）

作品：`literature-increment-tracking` Skill（Bohr Product 2026-12，search track，v2.0.0）。

## 好任务

一次性主题检索不是“文献追踪”。在持续科研追踪中，“新增”本身充满噪声：数据库索引与本地导入存在滞后，同一研究往往先以预印本出现、再以期刊正式版上线、随后可能产生版本修订、勘误或撤稿；同一批增量导入里常混有刚被索引的旧论文、跨源（Crossref / EuropePMC / 出版社响应）重复记录、无日期条目以及在上一次快照出现而本次未出现的记录。把这些统统当作“最新突破”推送会迅速摧毁订阅信噪比；把快照缺失误报为“本周期无更新”或把条目消失误报为“撤稿”，则会造成严重的科研误判。

本任务聚焦在组织方提供的本地增量导入状态、真实检索响应与保留引文图上，建立可回放、幂等、证据到记录级的追踪与筛选链路：**订阅与查询拆解 → 时区安全半开时间窗 `[start, end)` → 本地前后导入状态比对 → 预印本/正式版/更正/撤稿版本链合并 → 候选相关性筛选与保留引文图分析 → 误报压制与幂等提醒生成**。本作品明确遵守真实性边界：只基于给定本地增量导入状态与输入材料判定，绝不声称实时远程全库覆盖、全球首发/新颖性、未读全文结论或虚构引文与撤稿状态。

## 好作品

### 调用流程

```bash
SKILL_DIR=/skills/weekly-skill

# 1. 运行确定性增量追踪、Crossref/EuropePMC/出版社响应解包、引文图与候选筛选
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work

# 2. 状态幂等回放（可选）或受保护的 Agent 筛选依据补充（可选 --enrich）
python -B "$SKILL_DIR/scripts/run.py" \
  --input /input/case.json \
  --task /input/task.md \
  --out /app/output \
  --work /app/work \
  --state /app/work/delivery_state.json

# 3. 独立结构与证据溯源校验
python -B "$SKILL_DIR/scripts/validate.py" \
  --input /input/case.json \
  --result /app/output/result.json \
  --report /app/output/validation.json
```

### 核心架构与分工

1. **多源响应与本地增量状态解包（`scripts/run.py`）**：原生适配扁平快照、`local_import_states` / `import_states`、外部文件快照，以及真实 **Crossref**（`message.items`、`date-parts` / `date-time`、`container-title`、`relation.is-preprint-of`、`update-to`、`reference`）、**EuropePMC**（`resultList.result`、`firstIndexDate`、`firstPublicationDate`、`authorList`、`journalInfo`、`pubTypeList`）与出版社响应；同时盘点输入目录中的本地科研文档（记录 SHA-256 与头部标题/DOI 定位，不伪造未读全文）。
2. **稳定身份与版本链**：按 `arXiv 预印本根 > 最早 DOI > PMID > 归一化标题+第一作者+年份哈希` 生成跨快照稳定 `work_key`；同一快照内禁止纯标题模糊合并，持久标识符冲突时强制保持独立，标题关系仅在唯一目标簇时连接。
3. **严格变更分类与晚入库旧文献过滤**：内容签名排除入库时间戳，精确区分 `new`（`new_publication` / `newly_indexed_old`）、`updated`（`preprint_to_published` / `new_version` / `correction_or_erratum` / `metadata_update`）、`retracted`、`unchanged` 与 `absent`。撤稿判定同时支持状态字段、Crossref `update-to` 与撤稿声明边界（避免把医学术语如“clot retraction”误判为撤稿）。
4. **候选相关性排序、保留引文图与统一契约交付**：围绕 `research_question` 与 `subscription.queries` 输出带相关性得分、元数据完整度与筛选理由的 `candidates.csv` 及 `result["candidates"]`；从输入图文件与 Crossref `reference` 字段提取 `reference_graph`；完整输出统一外层字段（`case_id`、`result`、`evidence`、`status`、`uncertainties`）并原样保留、非空填充 `output_contract`。
5. **独立校验（`scripts/validate.py`）**：独立重读输入，逐条核对所有输入记录 100% 无重无漏覆盖、计数恒等、`absent != retracted`、原始与解析后时区时间戳溯源、无虚构 DOI 及全部产物 SHA-256 哈希。

## 好效果

**未在本地运行平台正式案例，不编造或声称任何官方基准分数或相对增益。** 正式对照由平台固定案例与白板完成。

本地合成端到端自测 `python -B scripts/selftest.py`（均标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`）全部通过（`SELF-TEST PASS`）：

| 验证项 | 实测结果 |
|---|---|
| 基础增量套件（5 previous + 11 current） | 精确产出 6 `new`、2 `updated`、1 `retracted`、1 `unchanged`、1 `absent`；5 条发送提醒、4 条按机读原因压制 |
| 时区半开区间 `[start, end)` | `2026-02-28T16:30Z` 正确换算至 `+08:00` 落入 3 月窗口；`2026-03-31T16:00Z` 恰处排他右端点被排除 |
| 晚入库旧文献与日期语义 | 发表日早于窗口起点且真实入库日在窗内判 `newly_indexed_old`；窗后发表与 `updated_at` 不误判 |
| Crossref + EuropePMC 多源套件 | 原生解析 `message.items`、`resultList.result`、`date-parts`、`relation.is-preprint-of` 预印本转正、`update-to` 撤稿，且标题含“Clot retraction”在未撤稿前不被误判为撤稿 |
| 保留引文图与本地文档盘点 | 从记录 `reference` 提取引文边与核心被引节点，盘点本地科学文档哈希与 DOI，非空填充全部 `output_contract` 键 |
| 幂等回放、预算、冷却期与异常状态 | `--state` 二次运行 0 重复推送；缺失 `current_snapshot` 判 `partial` 并与显式空列表 `[]` 严格区分；非法窗口安全降级 `partial` 且 0 误推；`validate.py` 全部 `ok: true`（0 errors） |

**已知限制**：本 Skill 不发起任何实时网络请求或定时外部抓取；缺失外部数据时仅能揭示索引滞后与字段缺失而不能跨网补齐；未提供的全文内容与引文关系保持缺失，绝不猜测或补造。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/search/challenge-1e85736f
