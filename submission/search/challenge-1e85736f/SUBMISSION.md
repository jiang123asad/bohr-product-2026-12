# SUBMISSION — 最新文献发现与追踪（challenge-1e85736f）

作品：`literature-increment-tracking` Skill（Bohr Product 2026-12，search track）。

## 好任务

一次性主题检索不是"追踪"。真实订阅里，"新"并不干净：数据库入库有滞后，同一篇论文先以
预印本出现、再以正式版上线、之后可能有修订或勘误；同一批结果混着刚被索引的旧文献、
跨库重复条目、撤稿记录和没有日期的脏数据。如果把这些都当成新发现推送，订阅很快会被
重复和误报淹没；如果因为某次快照缺失就报告"本周无新增"，则是更危险的静默漏检。

这个任务值得做，因为它要求把"增量"拆成可判定的状态：**新入库**、**新发表**、**版本更新**、
**撤稿**、**未变化**、**本次快照未出现**，并且对每一条给出可回放的依据。只有把
"没找到""没更新""被撤稿"分开，提醒才可信。

## 好作品

### 怎么用

```bash
# Installed path: /skills/weekly-skill
python "/skills/weekly-skill/scripts/run.py" --input /input/case.json --task /input/task.md --out /app/output
python "/skills/weekly-skill/scripts/validate.py" --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
```

需要避免重复推送时，把上一次结果作为只读状态传入：

```bash
python "/skills/weekly-skill/scripts/run.py" --input /input/case.json --task /input/task.md \
  --out /app/output --state /app/work/delivery_state.json
```

### 关键流程

1. **订阅与快照适配**：读取 `subscription`、`window`、`previous_snapshot` 和
   `current_snapshot`；也支持 `snapshots` 对、`previous_records`/`current_records`、
   两个顶层列表或带 `snapshot` 标签的单列表。快照哈希写入结果，保证可回放。
2. **稳定身份**：每条记录生成 DOI/arXiv/PMID/标题+作者+年份键；聚类优先
   arXiv 根（预印本→正式版不换 key）、最早 DOI、PMID、标题哈希。跨快照模糊匹配要求
   标题相似度 ≥0.95、第一作者一致、年份差 ≤2；同一快照内不做纯标题模糊合并。
   标题 fallback 遇到同类型持久标识冲突时不合并；标题形式的显式关系只在目标唯一时连接，
   多重匹配保持分离，避免把不同论文传递合并。
3. **变更判定**：签名由标题、DOI、arXiv、PMID、版本、状态、摘要哈希、期刊、类型组成，
   不含日期。分类为 `new`/`updated`/`retracted`/`unchanged`/`absent`；
   `updated` 再分 `preprint_to_published`、`new_version`、`correction_or_erratum`、
   `metadata_update`。
4. **时间窗**：半开区间 `[start,end)`，支持 IANA 时区；naive 时间按窗口时区解释，
   带 `Z`/偏移的时间先转换再比较。窗口原值与 ISO 偏移同时保留。
5. **误报压制**：`newly_indexed_old` 必须同时满足发表日严格早于窗口起点、真实
   entry/index 日期在窗内；未来发表不算旧文献，`updated_at` 不冒充入库日期。默认不提醒；
   无日期、窗口外、已投递、冷却期内、超出预算都有独立 reason。撤稿为 critical，优先排序。
6. **版本链与回放**：`version_chains` 记录 preprint→published→correction/retraction
   的角色、日期与跳转；每个 change 带 `key_derivation`、前后签名、快照索引和
   `alert_id`（确定性哈希）。结构化 evidence 逐条保留记录 id、来源/URL、标识符、
   原始字段名和 raw/parsed 日期，validator 独立对照输入。
7. **失败与幂等**：只有 previous 而 current 缺失时为 `partial`，明确列入 `missing`；
   显式空 current 与缺失 current 分开。非法窗口不发送提醒但仍是可校验的 partial 输出。
   同一输入重复运行得到相同 changes、alert ids、计数与 artifact 字节；
   `--state` 只读，不会二次推送。

### 适用条件

适用于"已有前后两次快照或一个窗口快照，需要产出增量清单和提醒"的场景。不适用于
实时抓取、定时调度、全文阅读、相关性排序或覆盖率评估。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数，也不声称相对基础 Agent 的分数增益。**
平台会用固定案例与白板生成对照；本提交不冒充该对照。

已实际完成的本地合成自测（`scripts/selftest.py`，明确标注
`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 | `SELF-TEST PASS` |
| 5 条 previous + 11 条 current | 6 new、2 updated、1 retracted、1 unchanged、1 absent |
| 版本链 | `arxiv:2401.00001` 正确标 `preprint_to_published`；另生成 `new_version` 与 `retraction` 链 |
| 撤稿 vs 消失 | 显式撤稿判 `retracted`；只在 previous 出现的论文判 `absent`，不误报撤稿 |
| 时区边界 | `2026-02-28T16:30Z` → `2026-03-01T00:30+08:00` 在窗内；`2026-03-31T16:00Z` → `2026-04-01T00:00+08:00` 恰在排他末端，判窗外 |
| 晚入库旧文献 | `2025-12-01` 发表、`2026-03-18` 入库 → `newly_indexed_old`，默认压制 |
| 无日期记录 | `missing_event_date` 压制，不硬塞进窗口 |
| 提醒数量 | 5 条 to_send（retraction 为 critical 且排第一），4 条 suppressed，reason 可机读 |
| 预算 | `max_alerts_per_window=2` → 2 条发送，其余 `budget_exceeded` |
| 冷却期 | 同 work 7 天内已有提醒 → `cooldown` 压制 |
| 状态回放 | 用第一次 `result.json` 作 `--state` → 0 条新提醒，5 条 `already_delivered` |
| 重复运行 | changes、alert ids、计数完全一致 |
| 独立校验 | `validate.py` → `ok: true`，0 errors，0 warnings |
| 日期语义 | 窗后发表 → `new_publication`；真实 added_at 在窗内、updated_at 在窗外且早已发表 → `newly_indexed_old` |
| 去重边界 | 唯一标题关系连接 preprint→published；一对多标题关系不合并；同标题但 DOI 冲突保持不同 work |
| 来源证据 | 每个 change 的 evidence 精确覆盖成员；保留 source/URL、原始 `2026-02-28T16:30:00Z` 与解析后 `+08:00` 日期，validator 通过 |
| current 失败状态 | current 键缺失 → `partial` + `missing=current snapshot`；显式 `current_snapshot=[]` → 与缺失区分 |
| 非法窗口 | `status=partial`、`window.valid=false`、0 条发送，独立 validator 仍通过结构校验 |
| 空快照 | `status: empty`，不补造记录 |
| 缺失输入 | `status: error`，写明路径 |
| 中文/UTF-8 | 日期与 JSON 输出均为 UTF-8 |

这些是工程可复现结果，不是平台评分。正式对照应由平台按题面生成。

## 文件与复现

- `SKILL.md`：用途、输入输出、工作流、判定规则、失败处理、限制
- `scripts/run.py`：增量引擎（Python 3.10+，仅标准库）
- `scripts/validate.py`：独立结构校验
- `scripts/selftest.py`：合成端到端测试
- `references/method.md`、`output-contract.md`、`failure-modes.md`
- `examples/mini_case.json`、`expected.md`（合成，明确标注）

版本 1.1.0。不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/search/challenge-1e85736f
