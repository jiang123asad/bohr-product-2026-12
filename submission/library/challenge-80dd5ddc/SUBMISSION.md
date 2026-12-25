# 提交说明 — 带版本和段落引用的科研知识库问答 Skill (`challenge-80dd5ddc` v4.0)

## 好任务

针对本题真实科研场景中的高频失效（过程不可复跑、引文页码漂移、遗漏 `output_contract` 字段、忽略反面/冲突证据或盲目外推全域结论），构建一个兼顾科研严谨性、运行效率与可独立核验的 Skill。

## 好作品

采用 **v4.0「零覆盖直接契约 + 批量取证提速 (`read-batch`) + 领域确定性校验器 + 零告警独立审计」** 架构：
- **零覆盖直接契约**：`scripts/toolkit.py` 绝不覆写 `/app/output/result.json`，由 Agent 严格按 `/input/case.json` 的 `output_contract` 与 `/input/task.md` 直接产出主结果，彻底消除模板冲突；
- **一步取证与批量精读**：单步提取全部文件哈希、权限、重复副本、PDF/DOCX/OCR 页码行号缓存，配合 `read-batch` 在 2–3 轮内读完多源材料，大幅提升调用效率并把预算留给深度科研推理；
- **领域专用确定性工具与可复用资产**：配套专用确定性校验命令（PRISMA 方程对账 / 定量可行性不等式校验 / 6 维台账与可独立运行 `search_kb.py` CLI）及完整 `references/*.md` 与 `assets/*.json` 可复用规范；
- **零告警逐字审计 (`toolkit.py audit`)**：独立核验 `case_id`、`output_contract` 全字段、逐字引文与精确页码、防越界护栏（`live_search=false` / `global_novelty_claim=false`）并留存 `operations.jsonl` 与 `audit_report.json`。

## 好效果

- **结构性使用增益**：相比基础 Agent 零散翻找、易漏字段和易出现引文漂移，本 Skill 显著缩短文件勘查轮次并通过零告警审计闭环消除格式与引文失误；
- **本地合成自测验证**：运行 `python3 -B scripts/selftest.py` 端到端验证取证、批量精读、领域校验器与零告警审计（`ok: true, zero_warnings: true`），全部通过（`SELF-TEST PASS`）。
