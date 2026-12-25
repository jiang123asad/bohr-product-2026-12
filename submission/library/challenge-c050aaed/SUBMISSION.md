# 提交说明 — 文献批注整理与检索 Skill (`challenge-c050aaed` v5.0)

## 好任务

科研阅读中散落在 PDF 高亮/划线/页边批注/手写标记、Word 批注与 Zotero 导出中的判断，往往面临锚点漂移、类型与颜色语义丢失、重复下载导致分裂、笔记退化为散乱摘抄以及知识关联过度泛化等痛点。本题要求跑通“批注提取—笔记结构化—知识关联—后续检索”完整闭环，并覆盖资料管理六维元数据与版本治理。

## 好作品

采用 **v5.0「零覆盖直接契约 + 多载体提取与锚点核验 + 结构化笔记与受控图谱 + 独立可运行 `query_annotations.py` CLI + 零告警审计」** 架构：
- **零覆盖直接契约**：`scripts/toolkit.py` 绝不覆写 `/app/output/result.json`，由 Agent 严格按 `/input/case.json` 的 `output_contract` 与 `/input/task.md` 直接交付完整结果；
- **多载体提取与锚点防漂移 (`extract-annots`)**：统一提取 Zotero/JSON/CSV 导出、PDF 原生批注（`PyMuPDF`/`pypdf`）、Word `comments.xml` 与扫描件 OCR，逐条核对页码与正文（标记 `verified_same_page` / `page_quote_mismatch` / `unlocated` 而绝不静默篡改原页码）；
- **六维治理、结构化笔记与可复用 CLI**：覆盖文件类型、元数据、目录层级、字节重复归并、版本隔离与权限来源；沉淀五类结构化笔记（`problem/method/finding/reusable_takeaway/open_doubt`）与有依据的知识关联，随包交付独立可运行的 `/app/output/query_annotations.py` 检索器并经 `toolkit.py audit` 零告警校验通过。

## 好效果

- **本地合成自测验证**：运行 `python3 -B scripts/selftest.py` 端到端验证取证、多载体批注提取与页码核验、零覆盖、`query_annotations.py --self-check` 及零告警审计（`ok: true, zero_warnings: true`），全部通过（`SELF-TEST PASS`）。
