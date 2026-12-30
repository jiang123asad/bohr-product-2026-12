# 可复现多步科研数据分析（reproducible-multistep-analysis）

Python 3.10+，标准库必需，`numpy`/`scipy`/`matplotlib` 可选（缺失时对应节点标为 skipped/blocked 并在报告与 `missing` 说明，不编造结果），离线运行。把此目录作为 Skill 加载（安装在 `/skills/weekly-skill`），脚本可在本目录单独调用。输入为 `/input/case.json`、可选的 `task.md` 及同目录实际表格；输出写到 `/app/output`，工作文件写到 `/app/work`。文中示例与测试均为合成数据，不代表正式案例。更换来源或规则需保留版本并重新测试。

推荐流程：`run.py` 跑整链（ingest → clean → analyse → visualise → report，一步一产物、节点输入输出记 SHA-256）→ 读 `contract_checklist.json`、`claim_ledger.json`、`audit_report.json` 与 `report.md` → `audit.py` 独立审计 → `validate.py` 独立校验 → 处理每条 error/warning 后交付 `/app/output/result.json` 与附件。

    python -X utf8 -B scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --seed 20261212
    python -X utf8 -B scripts/audit.py --result /app/output/result.json --out /app/output --input-dir /input
    python -X utf8 -B scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output

## run.py

输入 `--input case.json`、`--task task.md`、`--out /app/output`、`--work /app/work`、`--input-dir`（可选，默认取 case.json 所在目录）、`--seed`（默认 `20261212`）、`--outcome 列名` / `--group 列名`（可选，最高优先级）、`--stage run`。读取 CSV/TSV/TXT/DATA/DAT、XLSX/XLSM、SQLite/DB、JSON 表（自动探测编码、分隔符与表头行；表头全是数字的数据行判为无表头，保留首行并命名 `col_1..col_n`；SQLite 逐表读取；case 指明可读数据文件时只读这些文件，否则扫描目录；多表按行数取最大、并列时优先列名可读的表，全部候选写入 `00_ingest.json.candidate_tables`）。

结局列与分组列按固定优先级选取并把来源写进 `02_clean_summary.json.selection` / `03_analysis.json.selection`：`--outcome/--group` → case 的 `analysis_plan`/`plan` 或同义键（`outcome`/`response`/`target`、`group`/`treatment`/`factor` 等）→ `task.md` 文本线索（结局词 6 词窗口内 `compare`/`difference`/`effect`/`relationship`/`affecting` 等或后接 `differ`/`vary`/`depend on`；分组需 `by`/`across`/`between`/`among`/`per`/`within` 或后接 `groups`/`classes`/`species` 且为类别或整数编码列）→ 名称/结构启发式（类别列优先名 `group`/`treatment`/`condition`/`arm`/`cohort`/`class`/`species`/`category`；2–12 个整数的组名式数值列如 `class`=1/2/3 判为整数编码分组；结局按名提示 `strength`/`response`/`score`/`target`/`value`/`yield` 等，否则第一个非分组数值列）。plan 里写不带单位后缀的列名（如 `response`）可匹配带单位表头的列（如 `response_mg_L`）。

节点与产物：

| 节点 | 输入 | 输出 | 规则 |
|---|---|---|---|
| ingest | 表格文件 | `intermediate/00_ingest.json` | 路径、SHA-256、表名、行列、`column_profile`（推断类型/缺失/删失/唯一值）、`unit_table`（列名、去单位基名、单位、是否声明）、`candidate_tables`、`selected_rule` |
| clean | `00_ingest.json` | `01_cleaned.csv`、`02_clean_summary.json` | 精确重复去重并计数；`__source_row` 回指原始行号；缺失不插补，按 missing_kind 分类计数；表头单位只解析不换算；`outliers` 用稳健 modified z（0.6745*(x-median)/MAD > 3.5；MAD=0 退回 IQR 1.5×），只标记保留；记录 `selection` 来源 |
| analyse | `01_cleaned.csv` | `03_analysis.json`、`04_test.json` | 按组 n/mean/SD/median/Q1/Q3/min/max；Shapiro-Wilk（alpha=0.05）筛正态；两组 Welch t 或 Mann-Whitney U，多组 Welch ANOVA 或 Kruskal-Wallis；报精确 p、统计量、df、效应量、95% CI（Welch t）或中位差（U）；无分组但有其他数值列且 scipy 可用时做探索性 Spearman 关联筛查（`associations` 按 \|rho\| 降序、前 5 条写 claim，`associations_screened` 记数），节点 `completed`；无结局/无分组且无可筛特征/缺 scipy/n<2 时跳过或阻断并写 reason |
| visualise | `01_cleaned.csv` | `figure.svg`、`figure.png`、`intermediate/05_figure_spec.json` | 分组用均值柱 ± 1.96 SE 误差棒 + 抖动散点（标 n 与单位）；无分组且有最强关联特征用散点图 + OLS 趋势线（标题写 Spearman rho 与 n，`association` 写入 spec）；否则直方图；SVG 保留可编辑文字，PNG 300 dpi；缺 matplotlib 仍写 spec 并说明未出图 |
| report | 分析/图 spec | `report.md`、`claim_ledger.json`、`pipeline.json`、`run_manifest.json` | 每条结论一句 claim，带 checks 逐项回查；`report.md` 每个数字都有 `[Cxxx]`；撤回项单列 |

`claim_ledger.json` 每条 claim 含 `claim_id`、`section`、`text`、`value`、`unit`、`source`、`locator`、`method`、`checks`、`check_results`、`status`、`verification`、`report_line`。每个 check 为 `{artifact, locator, value, unit, sig, token}`：脚本重读 artifact 解析 locator，核对值与 `token`（按 `sig` 位有效数字格式化，正文直接写这个 token），任一项失败或 locator 对不上即 `unsupported` 并从正文撤回。`00_ingest.json`/`02_clean_summary.json`/`03_analysis.json`/`05_figure_spec.json` 用点路径 locator，`01_cleaned.csv` 支持 `rows`、`n_columns`、`row:<i>:<col>`。

`pipeline.json` 的每个节点带 `inputs`/`outputs` 相对路径和 `input_files`/`output_files`（`path`、`sha256`、`bytes`、`exists`），所有文件写完后统一加盖哈希；`run_manifest.json` 记录 seed、Python 与库版本、输入 SHA-256、`node_status`、command、`caveats`。`result.json` 顶层含 case_id、challenge_id、status、output_contract（原样）、summary、artifacts（路径/字节/SHA-256）、evidence（每条 supported claim 的 source/locator/checks）、missing（缺数据、缺列、缺能力、缺计划、被撤回 claim）、anomalies（outlier 标志、非 completed 节点、被撤回 claim）、uncertainty、sources、change_records、validation、pipeline、claim_ledger、counts、analysis、test、figure、manifest、ingest、clean_summary、cleaned_data、contract_checklist、audit；契约键按别名表映射到顶层（`report`/`report_md`→`summary`、`cleaned_data`/`cleaned`→`01_cleaned.csv` 相对路径、`audit_report`→`audit_report.json` 等），未识别键置 null 并在自检中列出，不编造内容。

`status` 为 `ok`/`partial`/`empty`/`error`；`partial` 表示有节点 skipped/blocked、claim 被撤回、契约字段未满足或审计未通过。空输入时 ingest 标 `failed`、`status=empty`，仍写出 `result.json`、`pipeline.json`、`claim_ledger.json`、`report.md`、`run_manifest.json`、`contract_checklist.json` 与 `audit_report.json`。

## audit.py

纯函数 `check_contract`（在 `common.py`，audit 与 validate 共用）、`verify_claim`、`dag_is_acyclic`、`audit_outputs(result_path, out_dir, input_dir)` 加 CLI：

    python -X utf8 -B scripts/audit.py --result /app/output/result.json --out /app/output --input-dir /input

重新读取 `result.json` 与磁盘上所有产物，逐项检查：`output_contract` 每个字段是否存在且类型符合（object/dict、array/list、string、number、integer、boolean、any），`result.contract_checklist` 与 `contract_checklist.json` 是否等于按当前 `result.json` 重算的结果；每个 claim 的每个 check 是否可解析、数值是否一致、`token` 是否等于格式化值、正文中每个数字是否都由某个 check token 支撑（反引号里的列名/组名/文件名不算结果数字）、主字段 `value/source/locator` 是否与对应 check 一致、`status` 是否与检查结果相符，报告里是否只引用 supported claim 且数字行都带 `[Cxxx]`；`pipeline.json` 节点 id 唯一、状态合法、边端点存在且 DAG 无环、每个节点的 `output_files` 与 `input_files` 存在且 SHA-256 与重算一致；`counts` 与 `00_ingest.json`、`02_clean_summary.json`、`01_cleaned.csv`（行数、列名、`__source_row` 非空唯一）、`03/04/05` 中间产物、`run_manifest.json` 之间的行守恒与计数对账；claim/check 的单位必须等于 `00_ingest.json` 对 outcome 的表头声明（`rows`/`observations`/`count` 豁免）；每个 supported claim 在 `evidence` 中有同 source/locator 的条目；有缺失值、outlier 标志、跳过/阻断节点或被撤回 claim 时必须分别出现在 `missing`、`anomalies`、`uncertainty`；`figure.svg` 存在可编辑 `<text>`。输出 `audit_report.json`（含 `contract_checklist`、`claims`、`pipeline`、`reconciliation`、`units`、`evidence`、`summary`），有 error 时退出 1。

## validate.py

    python -X utf8 -B scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output

保留 v1.0 全部结构检查（case_id、challenge_id、status、`output_contract` 原样保留、artifact 存在与 SHA-256、节点状态/边/seed、claim 计数与文本、报告引用与未引用数字行、manifest seed 与输入哈希、行守恒、figure svg/png 与可编辑文字），并新增：重算 `contract_checklist` 并与 `result.contract_checklist` 比对；逐条调用 `audit.verify_claim`；检查 DAG 无环与节点输出哈希；合并 `audit.audit_outputs` 的 error/warning；核对 `result.audit.ok` 与现场审计一致。写出 `validation.json`；存在结构性 error 时退出 1，warning 只记录不失败。

## selftest.py 与 test_audit.py

`selftest.py` 在临时目录跑六组合成用例并断言：① `mini_step.csv` + `mini_case.json`（31 行、3 组、1 条重复、2 个缺失）：去重 30、完整案例 28、5/5 步完成、18 条 claim 全部 supported、契约自检 5/5、审计与校验通过、两次运行 cleaned CSV 与 claims 一致、`__source_row` 非空唯一、每个节点输入输出都有 SHA-256；② `mini_nogroup.csv`：无其他数值列可筛，analyse skipped、`status=partial`、报告说明无分组、`missing` 记 missing_column、`anomalies` 记 step_skipped、无 p 值；③ `mini_outlier.csv`：表头 `response_mg_L` 解析为 `mg/l`、`time_h` 解析为 `h`、缺 1 行、99.0（第 17 行）被 modified z 标为 1 个 outlier 并保留、Shapiro 检出非正态后改用 Mann-Whitney U、`cleaned_data`/`report` 两个 string 契约字段正确映射；④ `mini_auto.csv`（无 analysis_plan）：`response_score` 由名称提示选中、数值编码 `class`（1/2/3）判为分组、Welch ANOVA、来源记为 `heuristic_name` / `heuristic_integer_code`、`status=ok`；⑤ `mini_assoc.csv`（无分组、有数值特征）：analyse `completed`、`associations_screened=2`、最强 `marker_a` rho=1、图为 `scatter`、报告写 Spearman；⑥ 任务文本计划与 CLI 覆盖：`task.md` 写 “Compare malic_acid across class.” 时 outcome 来自 `task_text`，加 `--outcome alcohol --group class` 后 CLI 覆盖生效且来源记为 `explicit_plan`；另做篡改测试：把 claim 的 value 改 1 后 `audit.py` 必须退出 1。`test_audit.py` 直接测纯函数（格式化 token、契约类型/缺字段/空值、表头单位拆分、稳健异常（极端值/常量列/小样本）、DAG 环、claim 校验的正反例与反引号豁免、`looks_like_data_row`（无表头判定/年份表头不误判）、`integer_coded`、`task_plan_from_text`（iris/wine/concrete/无关文本/`difference in` 句式）与无表头 CSV 读取）。

    python -X utf8 -B scripts/selftest.py
    python -X utf8 -B scripts/test_audit.py

两者分别以 `SELF-TEST PASS` 与 `PASS audit` 表示通过。`examples/run_example.sh` 给出最小复现命令。

## 通用说明

适用条件：手头有一张科研表格（CSV/TSV/TXT/XLSX/SQLite/JSON），想按可复核的多步流程完成描述统计、组间检验、作图和带证据的报告，或需要检查已有分析产物中数字、单位、哈希、契约是否对得上。最小输入是 `case.json`（`case_id`、`data_files`、可选 `analysis_plan`、`output_contract`）+ 表格；`task.md` 可选。

限制：单表、单结局、单设计，不做回归/混合模型/生存分析/因果识别/缺失插补；无分组时只做逐特征 Spearman 双变量筛查（不做多元回归，也不做多重比较校正）；多表按行数取最大、其余仅记入 `candidate_tables`/sources；表头单位只识别已知后缀或括号写法且不换算；异常筛查只标记保留；claim 回查保证数字可回指 artifact，不保证统计设计正确；`contract` 中未识别的键会如实记为缺失并降级为 `partial`，需要在 SKILL 调用前按 README 的别名表或人工补字段。

失败处理：`case.json` 不存在或不是 JSON 对象时退出 2 并写 `status=error` 的 `result.json`；无可读表时 `status=empty`；无结局列/无分组列/组内 n<2 时 analyse skipped 并写 reason；缺 scipy 时 analyse blocked、缺 matplotlib 时 visualise blocked；渲染失败捕获异常写入 `anomalies`/`uncertainty`；claim locator 解析失败时该 claim 撤回并在报告末尾与 `claim_ledger.json.unsupported` 列出；审计发现哈希、计数、契约或数字回查不一致时 `audit.py` 退出 1，先修复产物或用 `run.py` 重跑，不手改 `result.json` 绕过。

复现方式：在本目录用 `python -X utf8 -B` 运行 `selftest.py` 与 `test_audit.py`，应分别输出 `SELF-TEST PASS` 与 `PASS audit`；正式运行保留输入哈希、`run_manifest.json`、`pipeline.json`、`claim_ledger.json`、`audit_report.json` 与 `validation.json`；更换规则、阈值或契约别名后重跑 `test_audit.py`、`selftest.py` 并保留版本。
