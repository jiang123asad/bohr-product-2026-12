# 提交说明 — 带版本和段落引用的科研知识库问答 Skill (`challenge-80dd5ddc` v5.0)

## 好任务

针对本题真实科研流程中的核心痛点（过程不可复跑、引文页码漂移、遗漏 `output_contract` 关键字段、忽略冲突或反面证据、算术/去重/版本口径失真或越界宣称全域结论），构建一套兼顾科研深度、调用效率与独立可核验性的高可靠 Skill。

## 好作品

采用 **v5.0「零覆盖直接契约 + 全量取证与一轮全览 (`intake` + `summary-all` + `read-batch`) + 领域确定性校验器 + 零告警独立审计」** 架构：
- **零覆盖直接契约**：`scripts/toolkit.py` 绝不覆写 `/app/output/result.json`，由 Agent 严格按 `/input/case.json` 的 `output_contract` 与 `/input/task.md` 直接交付完整结果，彻底消除模板冲突；
- **高效取证与全格式读取**：单步提取全部 PDF（`PyMuPDF`/`pdftotext`/`pypdf` + 扫描件 OCR 回退）、DOCX/XLSX、MD/CSV/JSON/BibTeX/RIS 的 SHA-256 哈希、POSIX 权限、字节重复组与 `[P###:L####]` 页码行号缓存，配合 `summary-all` 与 `read-batch` 在 2–3 轮内通读全量材料；
- **领域专用确定性工具与完整可复用资产**：集成针对本题的确定性计算/物化/检索/约束校验子命令，配套 `references/*.md` 方法/契约/异常手册与 `assets/*.json` 受控规则词表，开箱可复用；
- **七点交卷自检与零告警逐字审计 (`toolkit.py audit`)**：独立核验 `case_id`、`output_contract` 全字段、精确页码逐字引文匹配、防越界护栏（`live_search=false` / `field_wide=false` / `global_novelty_claim=false`）及可执行 CLI 自检，留存 `operations.jsonl` 与 `audit_report.json`。

## 好效果

- **结构性使用与创新增益**：相比基础 Agent 零散翻找文件、易漏字段和易出现引文/算术偏差，本 Skill 显著压缩勘查轮次并通过零告警闭环审计消除格式、算术与引文漂移；
- **本地合成自测验证**：运行 `python3 -B scripts/selftest.py` 端到端验证取证、一轮全览、领域确定性校验与零告警审计（`ok: true, zero_warnings: true`），全部通过（`SELF-TEST PASS`），严格区分合成自测与平台官方评测成绩。
