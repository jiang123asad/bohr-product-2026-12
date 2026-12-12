# SUBMISSION — 证据绑定的纳米出版物

作品：`evidence-bound-nanopublications` Skill（`product-arena-09-0e8befd4`，Bohr Product 2026-12，Reading 14）。

## 好任务

把论文结论做成纳米出版物，真正的难点不是“写一个 JSON”，而是：

- 一段话里可能有三条独立断言，整段塞进一个字段就无法逐条判断真假；
- 断言必须绑定真正支撑它的最小证据片段，而不是同一节里的任意一句话；
- 主体、关系方向、否定、条件（pH、温度、剂量）不能丢；
- 来源（论文、作者、年份、版本、DOI）要能追回，缺失就是缺失；
- 断言与证据冲突、证据找不到、字段缺失时，要拒绝或标待审，而不是编一个看起来
  合理的对象。

本任务值得做，因为纳米出版物的价值在于“可机器读、可逐条核、可回溯”。一个可复核的
结果至少要有：单一 SPO、逐字证据、页码/段落/字符位置、来源元数据、质量检查、明确的
verified/needs_review/rejected 状态。

## 好作品

### 用法

```bash
python /skills/weekly-skill/scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python /skills/weekly-skill/scripts/validate.py --input /input --result /app/output/result.json
```

可选的 `/app/work/assertions.json` 提供 Agent 结构化断言；没有它时，Skill 给出
启发式候选并标 `needs_review`，不会假装已验证。

### 关键设计

- **断言拆解**：按 `;`、`, and/while/whereas/but` 拆复合句；只保留含 claim cue 的
  子句；每条断言是原文子句，不摘要、不补数字。
- **证据逐字绑定**：断言必须给 `quote` + `paragraph_id`；验证时要求 quote 在段落
  原文/raw block 中逐字出现，找不到就 `rejected`；绝不用邻近句替换。
- **SPO 受控词表**：`increases`、`decreases`、`associated_with`、`causes`、
  `no_effect`、`measured_as`、`part_of`、`reports`；`relation_id=rel:*`，外部
  ontology URI 为 `null`，不冒充已注册本体。
- **条件/极性**：提取 pH、温度、剂量、时间等条件；否定词决定 polarity；hedge
  （may/suggest/associated）与因果谓词同时出现时标 `causal_overreach`，不把相关
  升级成因果。
- **质量检查**：quote 缺失/找不到、段落不存在、subject/object 为空或不在证据中、
  数字不一致、无 locator → critical → rejected；过宽、证据过长、因果过度、否定因果、
  缺 DOI/title、重复断言 → warning → needs_review。
- **来源元数据**：source_id、DOI、title、authors、year、license、version；缺失写
  null，不编造。
- **JSON-LD 导出**：`npx:Nanopublication` + assertion/provenance/pubinfo；`@graph`
  节点数与断言数一致；同时导出 `assertions.csv` 扁平表。
- **状态诚实**：启发式/有 rejected → partial；全部 Agent 断言 verified → ok；
  无文本 → empty。confidence 是质量/出处分，不是“断言为真的概率”。

### 适用条件

适用于有正文文本、需要把结论拆成逐条可核知识单元的论文阅读任务。不适用于公式/图表
内部的像素级证据、跨论文实体消歧、外部数据库核验、OCR 扫描件，或需要签名/注册的
正式纳米出版物发布。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例与白板对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成 5 句论文 | 启发式抽取 ≥3 条候选，全部带逐字 quote，`status: partial` |
| 故意错误断言文件 | 4 条中 3 条 quote 通过、1 条伪造 quote 被拒；`partial` |
| 证据对象不在 quote | `object_not_in_evidence` → rejected |
| 修正后断言文件 | 2 条 verified，`status: ok` |
| JSON-LD | 2 节点 `@graph`，assertion/provenance/pubinfo 齐全 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 空输入 | `status: empty`，不生成断言 |
| `output_contract` | 原样保留，`nanopublications/quality` 可识别键填充 |
| 示例 mini case | 2 条 verified，5 个段落，JSON-LD 2 节点，0 errors |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 往往能把摘要改写成“断言”，但容易出现：整段一个字段、证据不是逐字、
对象不在证据里、把 may 写成 causes、缺 DOI 不标、失败后编一个来源。本 Skill 把
逐字 quote、locator、SPO、质量码和状态机变成可运行约束，并明确拒绝伪造证据。差异在
合成例上可复现；正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`mini_paper.txt`、`mini_assertions.json`、`expected.md`
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/product-arena-09-0e8befd4
