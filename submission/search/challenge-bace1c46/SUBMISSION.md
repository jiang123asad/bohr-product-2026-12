# SUBMISSION — 文献研究质量评估（challenge-bace1c46）

作品：`literature-quality-appraisal` Skill（Bohr Product 2026-12，search track）。

## 好任务

文献质量评估是系统综述、指南制定和论文评审的核心环节，也是最容易被"拍脑袋"的环节。
常见问题不是不会评价，而是评价不可复核：给一个没有规则的综合分；把"文中没写"直接当成
"高风险"；把"随机化"三个字当成低偏倚；把期刊影响因子当成研究质量；每个研究一段
自由文本，读者无法判断结论来自哪句话。

这个任务值得做，因为质量评估的输出必须是**可审计的判断**，而不是一个漂亮数字。研究者
需要知道：这个研究是什么设计；每个偏倚域为什么是低/有一些担忧/高；哪些条目根本没报告；
证据是否直接；精度是否足够；整体把握有多大。这个 Skill 把这些拆成固定域、固定判定规则、
逐条引文和可复算的置信度规则。

## 好作品

### 怎么用

```bash
# Installed path: /skills/weekly-skill
python "/skills/weekly-skill/scripts/run.py" --input /input/case.json --task /input/task.md --out /app/output
python "/skills/weekly-skill/scripts/validate.py" --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json
```

可选 agent 复核：

```bash
python "/skills/weekly-skill/scripts/run.py" --input /input/case.json --task /input/task.md \
  --out /app/output --judgments /input/judgments.json
```

一次运行写出 `result.json`、`appraisal.csv`、`appraisal.md`。`validate.py` 重读每个
研究的原文，逐条验证引文是否为原文子串，检查低/高判断是否都有证据、`not_reported` 与
`high` 是否互斥、计数与 reporting 比例是否自洽、contract 与哈希是否完整。

### 关键流程

1. **文本适配**：支持 `full_text`、按标题分段的 `sections`、摘要、`.txt`/`.md` 路径；
   `.pdf` 在安装 `pypdf` 时可抽取，否则明确降级为摘要/不可读，不伪造全文。
2. **设计识别**：优先读 `study_type`/`design` 字段，其次标题与摘要线索；覆盖 RCT、
   队列、病例对照、横断面、系统综述、诊断准确性、动物实验、体外、定性、模型、病例报告、
   协议；识别不了就 `unknown`，不猜。
3. **设计特异的偏倚域**：RCT 用随机化、偏离干预、缺失结局、结局测量、选择性报告；
   观察性研究用混杂、选择、暴露/结局分类、缺失、测量、选择性报告；系统综述用方案注册、
   检索、筛选、偏倚评估、合并、发表偏倚；诊断、动物、体外、定性各有自己的域。
4. **五级判定**：`low`（有明确方法细节）、`some_concerns`（部分或冲突）、`high`
   （文中有明确负面证据）、`not_reported`（文中没写）、`not_applicable`。
   **没写不等于高风险**；`high` 必须有原文负面句；`low`/`high`/`some_concerns` 都必须
   带逐字引文、章节和字符偏移。
5. **reporting 清单**：objective、design、setting、participants、eligibility、
   intervention、comparator、outcomes、sample size、statistics、effect estimates、
   adverse events、limitations、funding/COI、registration、data availability，加上
   设计特异条目；只报 reported / not_reported 与覆盖率，不把覆盖率叫质量分。
6. **directness**：有 PICO 就逐面判断 match/partial/mismatch/unknown；没有 PICO 就用
   问题词覆盖率并明确说明这是粗粒度替代。
7. **precision**：只抽取文中实际出现的样本量、效应量、95% CI、p 值；判断
   adequate/limited/very_limited/not_reported；不算 power、不换算 CI、不推导显著性。
8. **整体置信度**：按公开规则从设计、high 域数量、是否全文、directness、precision、
   reporting 和 NR 域数量推导，输出规则轨迹；这里的 confidence 是"这次评估在现有文本下
   的可信度"，不是 GRADE 的效应确定性。
9. **agent 复核**：可选 `--judgments` 覆盖某个域；非 `not_reported` 的覆盖必须带原文
   引文，找不到就拒绝并保留启发式判断，所有覆盖都披露。
10. **不下数字结论**：`numeric_quality_score` 与 `impact_factor` 永远为 `null`，
    不把期刊声望、引用数或接受概率混进研究质量。

### 适用条件

适用于"有全文/分段文本/摘要 + 需要结构化质量评估"的场景。不适用于替代同行评审、做
GRADE 证据表、做 meta 分析、或只凭标题就给质量结论。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数，也不声称相对基础 Agent 的分数增益。**
平台会用固定案例与白板生成对照；本提交不冒充该对照。

已实际完成的本地合成自测（`scripts/selftest.py`，示例明确标注
`SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 | `SELF-TEST PASS` |
| 研究数 / 设计 | 4 篇；`rct=2`、`cohort=1`、`systematic_review=1` |
| 全文 / 仅摘要 | 3 / 1 |
| 22 个域判定 | `low=12`、`some_concerns=2`、`high=2`、`not_reported=6`、`not_applicable=0` |
| 规范 RCT（s1） | 5 域中 4 low、1 NR；direct；precision adequate；reporting 17/20=0.85；整体 confidence `high` |
| 明确问题的队列（s2） | 30% 缺失 → `missing_data=high`；未预注册 → `selective_reporting=high`；整体 confidence `very_low` |
| 仅摘要 RCT（s3） | 4 个域 `not_reported`，`high_risk_domains=[]`；整体 confidence `low`；没有把"没写"判成高风险 |
| 系统综述（s4） | 6 个域全 low；direct；precision limited；整体 confidence `moderate` |
| 引文锚点 | 每个 low/some/high 域都有逐字引文；validator 重读原文全部通过 |
| NR 与 high 分离 | 两个列表逐研究互斥；s2 的 selection 是 NR，s2 的 missing_data 是 high |
| 独立校验 | `validate.py` → `ok: true`，0 errors，0 warnings |
| 重复运行 | 研究数组与 counts 完全一致 |
| agent 覆盖 | s3 randomization 覆盖为 low，`rule_id=AGENT`、`appraisal_mode=mixed`、计数 1 |
| 无效覆盖 | 引文不在原文 → 拒绝，保留 `not_reported`，记录 warning |
| 空输入 | `status: empty`，0 篇 |
| 缺失输入 | `status: error`，`missing` 写明路径 |
| 无编造指标 | `numeric_quality_score=null`、`impact_factor=null` |
| 中文/UTF-8 | 标题、摘要与 JSON 输出均为 UTF-8 |

这些是工程可复现结果，不是平台评分。正式对照应由平台按题面生成。

## 文件与复现

- `SKILL.md`：用途、输入输出、工作流、判定规则、失败处理、限制
- `scripts/run.py`：质量评估引擎（Python 3.10+，仅标准库；PDF 可选 `pypdf`）
- `scripts/validate.py`：独立结构校验（重点验证引文与 NR/high 分离）
- `scripts/selftest.py`：合成端到端测试
- `references/method.md`、`output-contract.md`、`failure-modes.md`
- `examples/mini_case.json`、`mini_judgments.json`、`expected.md`（合成，明确标注）

版本 1.0.0。不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/search/challenge-bace1c46
