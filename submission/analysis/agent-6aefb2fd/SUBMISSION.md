# SUBMISSION — 可复现多步分析（agent-6aefb2fd）

作品：`reproducible-multistep-analysis` Skill（2026-12 月度赛，data-analysis 赛道）。

## 好任务

“读表—清洗—检验—画图—写结论”看起来是五个动作，实际是一串依赖关系。基础
Agent 常把五步压成一段话：中间没有落盘文件，换了随机种子结果就变，报告里的
数字回指不到任何一张表；某一步跑不通时，用“可能”“建议进一步分析”把缺口盖过去。
审稿人无法判断结论是算出来的，还是写出来的。

这个任务值得做，因为多步分析的真正价值不是“一次生成”，而是“可以被另一个人
复跑、逐步检查、在失败处停下”。Skill 把 DAG、随机种子、中间产物和 claim ledger
作为一等输出；每条报告结论都带 `[Cxxx]`，能回指到具体 artifact 和 locator；无
法验证的结论会被撤回，而不是改写得更像真的。

## 好作品

### 怎么用

1. `python scripts/run.py --input /input/case.json --task /input/task.md --out /app/output --seed 20261212`
   - 按 `ingest → clean → analyse → test → visualise → report` 执行；每步写
     `intermediate/`，最后写 `pipeline.json`、`claim_ledger.json`、
     `run_manifest.json`、`report.md`、`figure.svg/png`。
2. 读 `pipeline.json` 的节点状态和 `claim_ledger.json` 的支持状态；不要绕过
   `blocked` 节点补写结论。
3. 修正输入/计划后重跑；`run_manifest.json` 记录 seed、输入 hash、库版本和命令。
4. `python scripts/validate.py --input /input/case.json --result /app/output/result.json --out /app/output`
   - 独立复核 DAG 无环、节点/产物一致、claim locator 解析、seed 确定性、行守恒和 contract。

### 关键设计

- **显式 DAG**：六节点、边和状态；`skipped/blocked/error` 不会被当成成功。
- **固定种子**：默认 `20261212`，写入 manifest；同一输入两次运行的 cleaned data
  和 claim ledger 完全一致。
- **中间产物**：`00_ingest.json`、`01_cleaned.csv`、`02_clean_summary.json`、
  `03_analysis.json`、`04_test.json`、`05_figure_spec.json`；报告数字从这里取。
- **claim ledger**：每条 `[Cxxx]` 有 `artifact`、`locator`、`value`、`status`；
  locator 解析不到或值不一致 → `unsupported`，从报告中撤回。
- **停在缺口**：无分组列 → analyse/test skipped，`partial`，报告明确说“没有做
  组间比较”；scipy 缺失 → 不编 p 值；matplotlib 缺失 → 仍写 figure spec。
- **行守恒**：输入行、去重行、完整案例、分析 n 全部对账；不插补。

### 适用条件

适用于单表、单主要结局、单设计的端到端分析。不适用于复杂混合模型、缺失数据
插补、因果识别或需要多表融合的项目；这些应拆成独立 Skill。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成输入 | 31 行，去重后 30 行，完整案例 28 行 |
| 步骤 | 5/5 完成 |
| claim 支持 | 全部 report claim 通过 locator 验证 |
| 确定性 | 两次运行的 cleaned data 与 claim ledger 一致 |
| 无分组用例 | analyse/test skipped，`status: partial`，报告解释原因 |
| 独立校验 `validate.py` | `ok: true`，0 errors |

这些数字只说明工程路径可跑通，不代表任何真实实验的分析结论。
