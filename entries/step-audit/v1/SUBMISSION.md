# SUBMISSION — 可复现多步分析（agent-6aefb2fd）

作品：`reproducible-multistep-analysis` Skill（2026-12 月度赛，data-analysis 赛道；v1.2 增量版）。

## 好任务

“读表—清洗—检验—画图—写结论”看起来是五个动作，实际是一串依赖关系。基础
Agent 常把五步压成一段话：中间没有落盘文件，换了随机种子结果就变，报告里的
数字回指不到任何一张表；某一步跑不通时，用“可能”“建议进一步分析”把缺口盖过去；
产物之间对不上时（CSV 少了行、图与统计不同源、契约字段漏填）也没有自检。
审稿人无法判断结论是算出来的，还是写出来的，更无法在出错时定位是哪一步。

这个任务值得做，因为多步分析的真正价值不是“一次生成”，而是“可以被另一个人
复跑、逐步检查、在失败处停下”。Skill 把 DAG、随机种子、中间产物、节点输入输出
哈希和 claim ledger 作为一等输出：每条报告结论都带 `[Cxxx]`，句子里的每个数字
都能回指到具体 artifact 和 locator；无法验证的结论会被撤回，而不是改写得更像真的。

## 好作品

### 怎么用

1. `python -X utf8 -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --seed 20261212`
   - 按 `ingest → clean → analyse → visualise → report` 执行；每步写
     `intermediate/`，最后写 `pipeline.json`、`claim_ledger.json`、
     `run_manifest.json`、`contract_checklist.json`、`audit_report.json`、
     `report.md`、`figure.svg/png` 与 `result.json`。task.md 已点名列时可在
     命令后加 `--outcome 列名 --group 列名` 显式指定结局/分组。
2. 读 `pipeline.json` 的节点状态与输入/输出哈希、`claim_ledger.json` 的 checks、
   `clean_summary.selection` 的选列来源与 `contract_checklist.json`；不要绕过
   `skipped/blocked` 节点补写结论。
3. `python -X utf8 -B scripts/audit.py --result /app/output/result.json --out /app/output`
   - 独立重读产物：契约字段存在性与类型、每个 claim 的每个 check（值、格式化
     token、正文数字、单位）、节点哈希与 DAG 无环、计数与行守恒、证据与
     missing/anomalies/uncertainty 覆盖。
4. `python -X utf8 -B scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 在保留的 v1.0 结构校验之上重算契约清单、逐条复核 claim、合并 audit 结果。
5. 修正输入/计划后重跑；`run_manifest.json` 记录 seed、输入 hash、库版本、节点状态与命令。

### 关键设计（v1.0 已有）

- **显式 DAG**：五节点、边和状态；`skipped/blocked/failed` 不会被当成成功。
- **固定种子**：默认 `20261212`，写入 manifest；同一输入两次运行的 cleaned data
  和 claim 逐字一致。
- **中间产物**：`00_ingest.json`、`01_cleaned.csv`、`02_clean_summary.json`、
  `03_analysis.json`、`04_test.json`、`05_figure_spec.json`；报告数字从这里取。
- **claim ledger + 停在缺口**：locator 解析不到或值不一致 → `unsupported` 撤回；
  无分组列 → analyse skipped、`partial`；缺 scipy/matplotlib → 不编 p 值、仍写 spec；
  行守恒（输入 = 去重后 + 重复；去重后 = 完整 + 缺失）。

### v1.2 增量补齐的薄弱点（真实数据集上的选列与无分组分析）

- **选列不再依赖假设的计划**：结局/分组按 `--outcome/--group` → case 的
  `analysis_plan`/同义键 → `task.md` 文本线索（“compare/difference/effect/
  relationship/affecting … 列名”、“… across/between/by 组列 [groups/classes/
  species]”）→ 名称/结构启发式四级优先，来源写入
  `02_clean_summary.json.selection` 与 `03_analysis.json.selection`。修复两类
  真实数据形态：数值编码分组列（如 `class`=1/2/3、`integer_coded` + 组名提示）
  过去被当成结局、导致“无分组”而无检验；结局按名称提示（`strength`/
  `response`/`score`/`target`/`value`/`yield` 等）选取，过去会误选第一列
  数值特征（如混凝土强度表误选 `cement`）。task.md 已点名列而启发式不一致时
  可用 `--outcome/--group` 覆盖重跑。
- **无分组时做关联筛查而不是停在一列描述**：没有分组列但还有其他数值特征
  时，逐特征计算探索性 Spearman 秩相关（双侧，无多重比较校正），
  `associations` 按 |rho| 降序、前 5 条写 claim（rho、p、配对数），节点
  `completed`；图改为最强特征对结局的散点图 + OLS 趋势线（标题记 rho 与 n，
  `association` 写入 `05_figure_spec.json`）；仍明确声明“没有做组间检验”。
- **输入读取更稳**：无表头的纯数值导出（如原始 UCI `iris.data` 快照）保留
  首行并按 `col_1..col_n` 命名，不再丢掉第一条记录；case 指明可读数据文件时
  只读这些文件，否则扫描目录；多表按行数取最大、并列优先列名可读者，全部
  候选与规则写入 `00_ingest.json.candidate_tables`/`selected_rule`；新增
  `.data`/`.dat` 后缀支持。
- **示例与测试同步扩充**：新增 `mini_auto.csv`（无 plan、数值编码 `class`、
  `response_score`）与 `mini_assoc.csv`（无分组、两个数值特征）两组合成
  夹具；`selftest.py` 增加自动选列来源、Welch ANOVA、关联筛查/散点图、
  task.md 计划与 CLI 覆盖断言；`test_audit.py` 增加
  `task_plan_from_text`（iris/wine/concrete/无关文本/`difference in`）、
  `integer_coded`、`looks_like_data_row` 与无表头 CSV 读取单测。

### v1.1 增量补齐的薄弱点

- **output_contract 字段自检**：`common.check_contract` 逐字段核对存在性、声明
  类型（object/array/string/number/integer/boolean/any）与空值，写出
  `contract_checklist.json` 并嵌入 `result.json`；未映射或类型不符的字段降级
  `partial` 并写入 `uncertainty`；契约别名表覆盖 report/summary、cleaned_data、
  audit_report 等常见写法并支持按产物文件名兜底；audit 与 validate 独立重算并
  比对存储清单。
- **每一步输入/输出可回查**：`01_cleaned.csv` 的 `__source_row` 修复为真实原始
  行号（此前写出为空列）；`pipeline.json` 每个节点加盖 `input_files`/
  `output_files` 的 SHA-256 与字节数；`audit.py`/`validate.py` 重算哈希并检查
  DAG 无环、边端点、节点状态和 `counts.steps*` 对账。
- **数值与单位回查**：每条 claim 从单一 value 扩展为多个 `checks`
  `{artifact, locator, value, unit, sig, token}`；正文直接写 `fmt_num` 生成的
  token，校验时重解析 locator、核对数值、核对 token 等于格式化值，并扫描正文
  中每个数字（反引号内的列名/组名/文件名除外）必须由某个 check 支撑；表头单位
  解析进 `unit_table`（如 `response_mg_L` → `mg/l`、`time_h` → `h`），claim 与
  check 的单位必须与表头声明一致；Welch t 增加均值差与 95% CI、Mann-Whitney
  增加中位差、报告增加统计量/df/效应量/Shapiro-Wilk 筛查的逐项数字。
- **异常与不确定单列**：`02_clean_summary.json.outliers` 用稳健 modified z
  （MAD，阈值 3.5；MAD=0 退回 IQR 1.5×）标记异常并保留原值，逐行写入
  `result.anomalies` 与报告 Anomalies 节；`result.missing` 列缺失数据（按
  missing_kind 分类）、缺列、缺能力、缺计划与被撤回 claim；`uncertainty` 只放
  限制与提示文字；三者各自独立成列。
- **最小合成示例与复现命令**：新增 `mini_outlier.csv`/`mini_outlier_case.json`
  （表头单位、缺失、极端值、非正态转向 Mann-Whitney、string 契约字段）、
  `examples/run_example.sh` 与 `test_audit.py`（纯函数单测），并扩充
  `selftest.py`（含篡改 claim 后 audit 必须退出 1 的负向测试）。

### 适用条件

适用于单表、单主要结局、单设计的端到端分析。不适用于复杂混合模型、缺失数据
插补、因果识别或需要多表融合的项目；这些应拆成独立 Skill。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS`（101 项断言） |
| 纯函数测试 `scripts/test_audit.py` | `PASS audit`（52 项断言） |
| 分组用例 | 31 行 → 去重 30 → 完整案例 28；5/5 步完成；18 claim、38 locator check 全部通过；契约 5/5 |
| 无分组用例 | analyse skipped，`status: partial`，报告无 p 值；缺失/异常单列；审计与校验通过 |
| 单位+异常用例 | `response_mg_L`→`mg/l`、`time_h`→`h`；15 完整 + 1 缺失；99.0（第 17 行）标 1 个 outlier 并保留；转 Mann-Whitney U；19 claim 全部通过；契约 7/7 |
| 自动选列用例 | 无 analysis_plan：`response_score`（`heuristic_name`）、`class`=1/2/3（`heuristic_integer_code`）→ Welch ANOVA；17 claim 全部通过；`status: ok` |
| 关联筛查用例 | 无分组：Spearman 筛查 2 个特征，`marker_a` rho=1、p=0、n=12；散点图；15 claim 全部通过；`status: ok` |
| task.md / CLI 覆盖 | task.md 点名列时 outcome 来源为 `task_text`；`--outcome/--group` 可覆盖并记为 `explicit_plan` |
| 确定性 | 两次运行的 cleaned data 与 claim 文本/值/token 一致 |
| 篡改测试 | 改 claim value +1 后 `audit.py` 退出 1 |
| 空输入用例 | `status: empty`，写全 result/pipeline/ledger/report/manifest/checklist/audit，audit 与 validate 通过 |
| 独立校验 `scripts/validate.py` | 全部合成用例均 `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实实验的分析结论。
