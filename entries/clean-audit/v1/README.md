# data-cleaning-audit 科研表格清洗与审计

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载（安装在 /skills/weekly-skill），脚本可在本目录单独调用。输入为 `/input/case.json`、可选的 `task.md` 及同目录实际表格；输出写到 `/app/output`，工作文件写到 `/app/work`。文中示例与测试均为合成数据，不代表正式案例。更换来源或规则需保留版本并重新测试。

推荐流程：`run.py --stage prepare` 生成保守基线与模板 → 阅读 `quality_report.md`、`profile.json`、`work_order_template.json` 与 `unresolved_items.csv`，把确认后的规则写入 `/app/work/work_order.json` → `run.py --stage finalize --work /app/work` → `validate.py` 与 `audit.py` 独立复核 → 核对 `result.json` 与契约清单后交付。默认不插补、不自动删异常、不在冲突解决前换算单位；`key_conflict` 即使 `duplicate_action=drop` 也保留全部行，除非显式 `drop_key_conflicts=true`。

## run.py

输入 `--input case.json`、`--task task.md`、`--out /app/output`、`--work /app/work`、`--stage prepare|finalize`。读取 CSV/TSV/TXT、XLSX/XLSM、SQLite/DB、JSON 表，自动探测编码、分隔符与表头行；排除输出目录避免重复运行自吞结果。字典取自 `data_dictionary`/`dictionary`/`variables`/`field_dictionary`/`codebook` 或字典文件；工单取自 `cleaning_workorder`/`work_order`/`cleaning_rules`/`processing_rules`（可为列表或 `{global, columns, drop_rows, rename}` 对象）。

逐列规则：字典类型（number/date/text）优先于推断类型；表头或字典单位解析为 base + unit；表头 `_mg_L`、`(µg/mL)` 等已知后缀才拆分。每个单元格按 `parse_cell` 分类为 `empty`、`declared`、`sentinel`、`censored_lower`、`censored_upper`、`non_numeric` 或数值/文本/日期；真值 `0` 保留。文本去首尾空白、mojibake 修复、数值科学计数法/千分位与单元格内单位都写入 `transform_map.csv` 与 `cleaning_log.csv`。日期按 `date_order`（auto/day_first/month_first）解析，歧义或无法解析分别记 `DATE_AMBIGUOUS`、`DATE_UNPARSED`。单位换算只对同族或明确等价（如 mg/L 与 µg/mL）执行，写出因子/偏移与原值；不兼容值置空并进 unresolved。物理越界只标记，稳健 z/IQR 只做 flag。

去重分 exact / near_key / key_duplicate / key_conflict 四类，主键来自工单 `dedup_key` 或 `sample_id` 等标识列（可与时间列组合）；规范化键按大小写、空白和标点归一。输出 `cleaned.csv`（或 `cleaned__<table>.csv`，含 `__record_id`、`__qc_flags`、`__source_row`）、`profile.json`、`schema_before.json`、`schema_after.json`、`cleaning_log.csv`、`transform_map.csv`、`before_after.csv`、`row_trace.csv`、`censored_values.csv`、`duplicates.csv`、`dropped_rows.csv`、`unresolved_items.csv`、`contract_checklist.json`、`audit_report.json`、`quality_report.md`、`cleaning_plan.json`、`work_order_template.json`、`result.json`。工单未识别字段不生效，写入 unresolved 与 uncertainty。输入行超过 30 万单元格时 `before_after.csv` 退化为仅改动单元格并记 `before_after_mode=changed_only`。

    python -B /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage prepare
    python -B /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --stage finalize --work /app/work

不适用于统计检验、建模、插补模型或从标签猜数据。`status` 为 ok/partial/empty/error；缺字典、单位冲突、不可读文件等会进入 `uncertainty` 与 `unresolved_items.csv`，不会静默填补。

## validate.py

输入 `--input case.json --result /app/output/result.json --out /app/output`。独立重读原始文件与产物，检查 case_id、challenge_id、status、契约原样保留、artifact/source 存在与 SHA-256、行守恒、cleaned 行数、schema 列来源、cleaning_log 字段、重复 id 可回查；并新增检查 `before_after.csv`、`row_trace.csv`、`unresolved_items.csv`、`contract_checklist.json`、`audit_report.json` 存在，row_trace 覆盖全部输入行且 kept/dropped 数与 counts 一致，每个 transform 记录在 before_after 中有改动单元格，unresolved 字段齐全，再调用 `audit.py` 重算 recount 与契约清单。退出 1 表示存在结构性 error；warning 不失败但写入 `validation.json`。

    python -B /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output

## audit.py

纯函数检查模块，CLI 入口为 `--result /app/output/result.json --out /app/output`（`--input` 仅兼容占位，契约从 result.json 读取）。`check_contract(contract, result)` 逐字段核对 presence 与期望类型（object/dict、array/list、string、number、int、bool、any），缺失或类型不符记 fail，未知契约键记 unmapped；`build_unresolved(issues, duplicates, profiles, global_rules, unknown_fields)` 生成未处理/不确定清单（单位不兼容、日期无法解析、非数值、物理越界、主键冲突、全列删失、请求未执行的插补、未知工单字段、未留痕改动、按列汇总的异常 flag），分 blocking=yes/no 并给出待确认内容；`recount(counts, logs, transforms, before_after, censored, duplicates, dropped, row_trace, unresolved, checklist)` 从 CSV 行重算输入/输出/删除行、缺失、删失、重复、异常、越界、单位、日期、文本、trace 与契约字段数；`run(payload)` 汇总为 `ok/contract_ok/recount_ok`，并在删除行超过 20%、异常 flag 超过 10% 单元格或存在单位不兼容时给出 warning。输出 `audit_report.json`，失败退出 1。

    python -B /skills/weekly-skill/scripts/audit.py --result /app/output/result.json --out /app/output
    python -B test_audit.py

只核对结构、类型与计数一致性，不判断清洗规则在科学上是否正确；契约字段为空值只给 warning；未在 before_after 中留痕的改动会进入 unresolved（blocking）。

## selftest.py 与 test_audit.py

`selftest.py` 在临时目录用 `examples/mini_case.json` + `examples/mini_data.csv`（13 行合成数据）跑完整流程：prepare、validate、audit、finalize（duplicate_action=drop）、再次 validate/audit，并断言去重、缺失类型、单位换算、文本去空格、物理边界、before_after/row_trace/unresolved/契约清单与 `test_audit.py`。`test_audit.py` 用内联合成数据直接测纯函数：契约类型、未映射键、recount 不一致、未处理项分类与 blocking。两者均以 `SELF-TEST PASS` / `PASS audit` 表示通过。

    python -B selftest.py
    python -B test_audit.py

## references 与 examples

- `references/method.md`：输入规范化、缺失类型学、去重、单位、边界、日期与文本、逐行追溯、行守恒与确定性。
- `references/output-contract.md`：result.json 与全部产物字段说明。
- `references/failure-modes.md`：失败模式、响应与永不执行的动作。
- `examples/`：合成夹具、预期计数与示意输出（工程验证，不是正式答案）。
