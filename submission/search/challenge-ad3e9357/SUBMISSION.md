# SUBMISSION — 专利与技术文献检索（challenge-ad3e9357）

作品：`patent-technical-search` Skill（Bohr Product 2026-12，search track）。

## 好任务

专利检索的难点不是"搜到一批号码"，而是把一批公开号整理成可判断的技术情报：同一发明的
多个成员（US/EP/WO/CN/JP/KR）要合并成一个同族；每个同族要有代表成员、最早优先权、
受让人、法律状态和权利要求；标题相近但优先权/受让人不同的申请必须区分为独立发明；
法律状态有时效和来源限制，不能凭 kind code 就下结论；技术相关性不能等同于权利要求
保护范围，更不能变成"侵权/自由实施"意见。

这个任务值得做，因为专利数据天然重复、跨语言、跨法域，且法律状态极易过期。研究者真正
需要的是：这个同族包含哪些成员，代表成员是谁，优先权是哪天，独立权利要求几条，法律
状态是什么、截至哪天、来源是什么，技术相关在哪几个特征上，哪些"看起来一样"的家族其实
是独立发明。这个 Skill 把这些固化成一条可复核的链路。

## 好作品

### 怎么用

```bash
# Installed path: /skills/weekly-skill
python "/skills/weekly-skill/scripts/run.py" --input /input/case.json --task /input/task.md --out /app/output
python "/skills/weekly-skill/scripts/validate.py" --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
```

一次运行写出 `result.json`、`families.csv`、`claims.csv`、`report.md`。
`validate.py` 重读输入，检查每条公开号是否恰好属于一个同族、代表成员是否在成员列表、
优先权是否取最早、权利要求计数是否自洽、相关性分数能否从文本复算、法律状态是否有
caveat、失败来源是否保留、contract 与哈希是否完整。

### 关键流程

1. **公开号规范化**：NFKC、大写、去空格/逗号/斜杠/连字符，拆成国家码+号体+kind code。
   `US 10,000,001 B2` → `US10000001B2`，`WO2020/123456 A1` → `WO2020123456A1`；
   原文保留，解析失败不伪造。
2. **同族合并**：并查集，依次按显式 `family_id`、共享优先权号、共享申请号、以及
   "标题相似度 ≥0.97 + 第一受让人相同 + 优先权日期相同"的保守模糊规则合并。
   仅标题相似不合并；不同显式 family id 不被标题规则合并。
3. **代表成员**：优先 reported granted，其次有授权日、授权型 kind code、有权利要求、
   最早公开；输出选择理由。代表成员必须真实属于该同族。
4. **优先权**：取成员最早优先权日，列出所有优先权日和优先权号；成员不一致时保留最早
   日期并记录 `priority_date_conflict`。
5. **权利要求**：解析编号权利要求，区分独立/从属，抽取 `claim 1`、`claims 1-3`、
   `claim 1 or 2` 等依赖关系，分类 method/apparatus/composition/use/computer/other；
   没有权利要求就 `claims_available=false`，不生成权利要求。
6. **法律状态**：把 reported 状态映射为 granted/pending/expired/lapsed/revoked/
   abandoned/published/unknown；没有 reported 状态时，B/C/U kind code 只能得到
   `granted_inferred`（低置信度）。每个同族带 as-of 日期、来源、confidence 和
   "不是法律意见、需查官方登记簿"的 caveat。
7. **技术相关性**：用任务给出的 query features 匹配标题（权重 1.0）、权利要求（0.9）、
   摘要（0.7）；分数为每个特征最高权重的均值，分 high/medium/low/none/unknown；
   另算独立权利要求层面的 claim_score，并明确"这是词汇相关性，不是保护范围"。
8. **独立发明区分**：两两比较同族；标题相似但优先权/受让人不同 → `independent`；
   共享优先权却分开 → `possible_same_invention`；相似但无法判定 → `needs_review`。
   相似标题绝不自动合并。
9. **检索覆盖**：保留 query、source、date、hits、matched/unmatched hit ids；失败来源
   （timeout/403/429 等）进入 `failed_sources`，绝不当作零结果；没有检索日志就明确说
   覆盖率无法证明。
10. **不提供法律意见**：不判断有效性、侵权、可执行性或自由实施；`not_legal_advice=true`，
    每个同族都有 caveat。

### 适用条件

适用于"已有专利公开号/同族导出 + 需要同族去重、权利要求、法律状态和技术相关性"的场景。
不适用于替代官方同族服务、法律意见、权利要求解释、无效/侵权分析或实时专利数据库检索。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数，也不声称相对基础 Agent 的分数增益。**
平台会用固定案例与白板生成对照；本提交不冒充该对照。

已实际完成的本地合成自测（`scripts/selftest.py`，示例明确标注
`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 | `SELF-TEST PASS` |
| 记录 / 同族 / 成员 | 8 条公开 → 5 个同族 → 8 个成员（无重复、无遗漏） |
| 同族规模 | F1=3（US/EP/WO）、F2=2（CN/US）、F3/F4/F5 各 1 |
| 代表成员 | F1=`US10000001B2`、F2=`US10000002B2`（均为 granted 成员） |
| 优先权 | F1=2018-01-01、F2=2019-05-01、F3=2020-02-01、F4=2018-06-01、F5=2020-03-01 |
| 法律状态 | granted=3、pending=1、unknown=1 |
| 权利要求 | 10 条；独立 4、从属 6；F1 1 独/2 从；F5 无权利要求 |
| 独立发明区分 | F1 与 F4 标题相似度 1.0，但优先权/受让人不同 → `independent`，不合并 |
| 技术相关性 | F1/F4 high=0.78；F2 low=0.20；F3 none=0.00；F5 low=0.14 |
| 检索对齐 | Q1 命中 F1/F4，Q2 命中 F2，Q3 0 命中；F3/F5 无查询命中 |
| 来源失败 | J-PlatPat timeout 保留在 `failed_sources`，`status=partial` |
| 缺权利要求/状态 | F5 标记 `claims_unavailable`、`legal_status_uncertain`，`needs_review=true` |
| 法律 caveat | 每个同族都有 as-of + 官方登记簿核验提示；`not_legal_advice=true` |
| 独立校验 | `validate.py` → `ok: true`，0 errors，0 warnings |
| 重复运行 | families 与 counts 完全一致 |
| 空输入 | `status: empty`，0 同族 |
| 缺失输入 | `status: error`，`missing` 写明路径 |
| 无编造 | 所有成员公开号均来自输入；无编造权利要求、日期、受让人或法律状态 |
| 中文/UTF-8 | 受让人名、报告与 JSON 输出均为 UTF-8 |

这些是工程可复现结果，不是平台评分。正式对照应由平台按题面生成。

## 文件与复现

- `SKILL.md`：用途、输入输出、工作流、判定规则、失败处理、限制
- `scripts/run.py`：同族/权利要求/法律状态/相关性引擎（Python 3.10+，仅标准库）
- `scripts/validate.py`：独立结构校验（重点检查同族覆盖与相关性复算）
- `scripts/selftest.py`：合成端到端测试
- `references/method.md`、`output-contract.md`、`failure-modes.md`
- `examples/mini_case.json`、`expected.md`（合成，明确标注）

版本 1.0.0。不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/search/challenge-ad3e9357
