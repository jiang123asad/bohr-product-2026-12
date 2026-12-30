---
name: reproducible-multistep-analysis
description: 把一张科研表格按显式 DAG 跑成可复核的多步分析：读入 → 清洗 → 统计检验 → 作图 → 报告，逐步写中间产物并给每个节点的输入/输出记 SHA-256；每条报告数字都是 claim，带 artifact、locator、数值、单位与文本 token 逐项回查，解析不到或对不上的结论自动撤回；异常值只标记不删除，缺失、异常与不确定分列，并按 output_contract 逐字段自检存在性与类型。Use when a task provides a raw CSV/TSV/XLSX/SQLite/JSON table and asks for an end-to-end analysis, a multi-step or reproducible pipeline, intermediate artifacts, a claim-to-evidence ledger, group comparison, descriptive statistics, assumption checks, an auditable report, or honest partial results when a step cannot run.
---

# 可复现多步科研数据分析

先读 /input/case.json、task.md 及其引用的实际表格和 output_contract，按原问题、范围、字段语义和输出契约制作验收清单；保留 case_id、全部契约键名、类型和枚举。只处理授权材料，以原件为准，不按文件名或领域标签猜内容或补造数据。工作区为 /app/work，及早把已验证部分保存在 /app/output，明确未完成处。示例均为演练数据，不能用于正式答案。

流程是一条显式 DAG：`ingest → clean → analyse → visualise → report`。每个节点先写中间产物再做下一个节点；每个节点的 `inputs`/`outputs` 在 `pipeline.json` 中带实际路径、字节数与 SHA-256；报告里出现的每个数字都对应 `claim_ledger.json` 中一条 claim 的一个或多个 locator check（artifact + locator + 精确数值 + 单位 + 写进正文的格式化 token）。任何一步缺少依据（无结局列、无分组列、缺 scipy/matplotlib、行数太少、locator 对不上）都停在缺口并把节点标为 `skipped`/`blocked`，不写没有算过的结论。没有分组列时绝不编组间差异；若表里还有别的数值列，改做逐特征 Spearman 关联筛查并在报告里标明是探索性相关。

1. 清点输入并读契约：读 /input/case.json、task.md、output_contract 和同目录实际表格（CSV/TSV/TXT/DATA/DAT、XLSX/XLSM、SQLite/DB、JSON 表），记录文件路径、SHA-256、表名、行列数、列名、每列推断类型、缺失/删失计数与表头单位；无表头的纯数值导出（如原始 iris.data 快照）保留首行并按 `col_1..col_n` 命名；多文件时 `00_ingest.json.candidate_tables` 列出全部候选与选择规则。结局列/分组列优先级：`--outcome`/`--group` 命令行 → `analysis_plan`/`plan` 或 case 同义键（`outcome`、`response`、`target`、`group`、`treatment`、`factor` 等）→ task.md 文本线索（“compare/difference/effect/relationship/affecting … <数值列>”、“… across/between/by <分组列> [groups/classes/species]”）→ 固定启发式（类别列、组名式整数编码列如 `class`=1/2/3、名称提示 `strength`/`response`/`score`/`target`/`value`/`yield` 的数值列或首个非分组数值列）。选中的来源（`explicit_plan`/`task_text`/`heuristic_*`）写入 `selection` 并进入限制说明；不要在没计划时按领域标签猜列。
2. 运行整链：`python -X utf8 -B /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --seed 20261212`（task.md 已指明结局/分组列时也可加 `--outcome 列名 --group 列名` 覆盖）。脚本按 DAG 依次写 `intermediate/00_ingest.json` → `01_cleaned.csv` → `02_clean_summary.json` → `03_analysis.json` / `04_test.json` → `05_figure_spec.json`，再写 `report.md`、`pipeline.json`、`claim_ledger.json`、`run_manifest.json`、`contract_checklist.json`、`audit_report.json` 与 `result.json`。中途停止时已完成节点与文件仍可检查。
3. 清洗口径：精确重复行去掉并在 `02_clean_summary.json` 记录行数与 `__source_row`；缺失值不插补，按完整案例计数并分类型记录（empty/declared/sentinel/censored/non_numeric）；表头单位（如 `response_mg_L` → `mg/l`、`time_h` → `h`）只解析不换算；结局值用稳健 modified z（MAD，阈值 3.5；MAD=0 时退回 IQR 1.5×）筛查异常，只标记并保留，不删值、不改值，逐行写入 `anomalies`。
4. 统计与作图：按组给 n、mean、SD、median、IQR、min、max；用 Shapiro-Wilk（alpha=0.05）筛正态性，两组用 Welch t 或 Mann-Whitney U，多组用 Welch ANOVA 或 Kruskal-Wallis；报告精确 p、统计量、df、效应量与可用的 95% CI。无分组列但还有其他数值列时，做探索性 Spearman 秩相关筛查（`associations` 按 |rho| 降序，前 5 条写 claim，注明无多重比较校正），图用最强特征对结局的散点图加 OLS 趋势线；没有可筛特征才用直方图。分组图用均值柱状图（均值 ± 1.96 SE 误差棒 + 抖动散点，标 n 与单位）；图为可编辑文本 SVG + 300 dpi PNG，并写 `05_figure_spec.json`。
5. 逐条回查：脚本对每条 claim 的每个 check 重新读取 artifact 并解析 locator，核对数值（1e-9 相对容差）、格式化 token 与正文数字一一对应、单位与表头声明一致；解析失败或值不一致的 claim 置为 `unsupported`，从正文撤回并列在报告末尾与 `missing`/`anomalies` 中，不改写成看起来成立的句子。报告里不允许出现没有 `[Cxxx]` 的带数字结果行。
6. 复核与交付：运行 `python -X utf8 -B /skills/weekly-skill/scripts/audit.py --result /app/output/result.json --out /app/output` 与 `python -X utf8 -B /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`，逐条处理 error：契约字段缺失或类型不符、节点输入/输出哈希对不上、DAG 有环、计数不守恒、claim 数字未回查、单位与表头不一致、异常/缺失未单列。不能消除的写入 `uncertainty`/`missing`/`anomalies`，不静默修改。最后重开 `result.json`，核对 case_id、`output_contract` 原样保留、`contract_checklist` 全部 ok、`artifacts` 路径/字节/SHA-256 对得上，区别原始值、换算、推论与未确认。

## 输出

| 文件 | 内容 |
|---|---|
| `result.json` | case_id、status、output_contract（原样）、契约别名、summary、artifacts（含 SHA-256）、evidence（每条 supported claim 的定位与 checks）、missing、anomalies、uncertainty、pipeline、claim_ledger、counts、analysis、test、figure、manifest、ingest、clean_summary、cleaned_data、contract_checklist、audit |
| `report.md` | 每句结果带 `[Cxxx]`；含 Data、Cleaning、Analysis、Anomalies、Figure、Limitations 与 Explicit limits |
| `pipeline.json` | 5 个节点的 status/order/depends_on/inputs/outputs 及 `input_files`/`output_files` 的 SHA-256；edges；seed |
| `claim_ledger.json` | 每条 claim 的 text、value、unit、source、locator、method、checks、check_results、status |
| `run_manifest.json` | seed、Python 与库版本、输入 SHA-256、node_status、command、caveats |
| `contract_checklist.json` | output_contract 逐字段的存在性、期望类型、实际类型、映射目标与空值标记 |
| `audit_report.json` | 独立审计：契约、claims、pipeline 哈希、计数对账、单位、证据、missing/anomalies |
| `intermediate/00_ingest.json` | 来源路径/哈希、表名、行列、`column_profile`、`unit_table`、`candidate_tables`、`selected_rule` |
| `intermediate/01_cleaned.csv` | 去重后的分析表，带唯一 `__source_row` 回指原始行 |
| `intermediate/02_clean_summary.json` | 去重/缺失/完整案例计数、`selection`（结局/分组来源）、`outliers` 筛查与 `flagged` 行 |
| `intermediate/03_analysis.json` | 分组描述统计、正态性筛查、检验结果、alpha、effect、exploratory、`selection`、`associations`（无分组时的 Spearman 筛查） |
| `intermediate/04_test.json` | 检验对象（method、statistic、df、p、CI、效应量或 skip reason） |
| `intermediate/05_figure_spec.json` | 图型、n、dpi、单位、坐标轴、误差棒与分组摘要或 `association` |
| `figure.svg` / `figure.png` | matplotlib 可用时渲染；缺库时写 spec 并说明未出图 |

## 专项检查

按契约与 `column_profile`/`unit_table`/`selection` 逐列核对输入：行数、列数、推断类型、缺失/删失计数、表头单位与选中的 outcome/group 是否与 task.md/计划一致（来源写进 `selection`；若 task.md 明确点名了列而自动选择不一致，用 `--outcome/--group` 重跑并在 `uncertainty` 说明）；缺列、缺计划或单位未声明记入 `missing` 与 `uncertainty`，不猜。在工作区按 README 组织实际输入，运行 `python -X utf8 -B /skills/weekly-skill/scripts/run.py --input /app/.../case.json --out /app/output`，处理每条异常。

逐条核对 claim：每个 check 的 artifact#locator 可解析、数值与 `value` 一致、`token` 等于按 `sig` 位有效数字格式化后的值、正文中每个数字都能在 checks 里找到、check 单位与表头声明一致；检查 `report.md` 的 `[Cxxx]` 全部 supported 且无未引用数字行。在工作区按 README 组织实际输入，运行 `python -X utf8 -B /skills/weekly-skill/scripts/audit.py --result /app/output/result.json --out /app/output`，处理每条 error 与 warning。

复核依赖与证据链：`pipeline.json` 无环、节点输入/输出文件存在且 SHA-256 与重算一致、`counts` 与 `00_ingest.json`/`02_clean_summary.json`/`01_cleaned.csv` 的计数守恒、`counts.steps*` 与节点状态一致、`run_manifest.json` 记录 seed 与输入哈希、`result.artifacts` 哈希可验、`output_contract` 每个字段通过类型自检。在工作区按 README 组织实际输入，运行 `python -X utf8 -B /skills/weekly-skill/scripts/validate.py --input /app/.../case.json --result /app/output/result.json --out /app/output`，处理每条异常。

## 限制与不适用

- 一次运行处理一张主表（多表取行数最多者、并列时优先列名可读者，全部候选列在 `00_ingest.json.candidate_tables`；其余文件列入 sources 但不合并），一个主要数值结局、一个分组或设计；不做多元回归建模、混合模型、生存分析、因果识别或缺失插补。无分组列时仅做逐特征 Spearman 双变量筛查（探索性、无多重比较校正），不能解释为组间差异或因果效应。
- 表头单位只识别已知单位后缀/括号，不做数值换算；单位不明时按原列数值报告并在 `uncertainty` 说明。
- 异常筛查是筛查不是判决：flagged 行保留在主分析中，是否剔除需研究者另行决定并重跑。
- claim 回查保证数字与 artifact 一致、可回指，不保证统计设计科学上正确；设计错误时数字仍可追溯但结论可能不成立。
- `status=partial` 表示有节点 skipped/blocked、有 claim 被撤回或有契约字段未满足；`empty` 表示没有可读表；`error` 表示 case.json 不可读。部分结果可交付，编造结果不可交付。
