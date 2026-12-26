# SUBMISSION — 科研资料入库、版本管理与归档 Skill

## 好任务

本 Skill 面向科研课题组资料交接、数据馆藏修复与长期归档中的**“科研资料入库、版本管理、索引检索与可验证归档”**任务：对给定有限科研文件集合进行逐字节盘点、多格式元数据抽取、别名与行政版本说明归并、内容级去重与版本链重建、工单检索/问答核验，以及内容寻址归档与无损回滚。

- **适用对象与场景**：包含论文 PDF、Word/Markdown 分析草稿、Excel/CSV 实验数据表、仪器原始导出文件、别名文件及行政版本备注的科研资料库整理、结题归档与工单核查。
- **典型输入与期望产出**：输入为 `/input/case.json`（含可选的声明清单、别名映射、版本备注、检索/问答工单与 `output_contract`）、`/input/task.md` 及 `/input/**` 下的真实文件；产出为统一外层字段与完整契约字段齐全的 `/app/output/result.json`、`manifest.csv`/`manifest.json`、逐文件带字段出处定位的 `metadata/F*.json`、内容寻址归档目录 `archive/` 与独立校验清单 `archive/SHA256SUMS`、全文与元数据检索索引 `library_index.json` + 独立检索工具 `search_library.py`、以及恢复与回滚计划 `restore_plan.json` + 独立校验/回滚工具 `rollback_archive.py`。
- **明确不处理的情况**：不移动、不重命名、不删除任何原始输入文件；不联网抓取外部未提供的 PDF、私有 Zotero 账户或出版商修订记录；缺失字段保持 `null` 并显式登记，绝不靠猜测编造元数据或答案。
- **为什么值得做**：科研资料整理最常见的断链风险在于“只给分类建议不落库”“同名覆盖导致版本链断裂”“对无权限/二进制/特殊字符文件静默跳过”以及“没有哈希和回滚记录导致半年后无法信任”。通过内容哈希寻址、字段级出处追踪和独立可复跑校验脚本，可把杂乱资料批次转化为可检索、可交接、可独立复核的馆藏资产。

## 好作品

Skill 由 `SKILL.md` 与模块化确定性脚本协同构成：

1. **`SKILL.md`**：定义三步零覆盖（Zero-Clobber）执行工作流（`--stage intake` 非破坏性全量盘点、导出完整全文 `/app/work/documents_fulltext.md` 与 `/app/work/briefing.md` -> 结合正文与行政备注精修元数据/版本链、处置冲突、回答检索问答工单并写入 `enrichment.json` -> `--stage finalize` 同步重构索引清单与 `validate.py` + `rollback_archive.py --verify` 双重独立核验）。
2. **`scripts/skillkit.py`（多格式安全抽取与契约适配层）**：集成多后端文档解析能力（PDF 依次支持 `PyMuPDF/fitz`、`pdftotext`、`pypdf`、`PyPDF2`；DOCX 解析 `word/document.xml` 与 `docProps/core.xml`；XLSX 解析共享字符串与工作表；文本支持 UTF-8/GB18030 自动解码与二进制 NUL 字节保护），并提供对无权限（`PermissionError`）文件的安全隔离与 `output_contract` 零空值精确映射。
3. **`scripts/run.py`（入库、版本链、工单索引与归档主引擎）**：
   - **内容哈希去重与版本链重建**：精确区分字节完全一致的重复件（`sha256`）、换行规范化一致副本（`normalized_text_sha256`）与实质内容演进的版本链；支持结合文件名词干、别名映射（`aliases`）、行政版本说明（`supersedes` / `version_notes`）、时间戳与文本差异行号重建 `V001..` 版本链及逐级差异摘要。
   - **异常显式登记**：对哈希不符（`hash_mismatch`）、无读取权限（`permission_denied`）、跨目录同名异构冲突（`basename_collision`）、声明缺失文件（`missing_declared_file`）及二进制无法抽文本（`unreadable_file`）逐项生成带定位符的冲突记录，绝不静默跳过。
   - **可检索索引与工单闭环**：自动生成 `library_index.json` 并执行工单中的检索与问题核查，优先命中最新有效版本（`is_latest`）并保留被替代版本溯源。
4. **`scripts/search_library.py` 与 `scripts/rollback_archive.py`**：随输出交付两个独立可复用 CLI 工具，支持按关键词/DOI/别名/`--latest-only` 检索资料库，以及独立复算 `archive/SHA256SUMS` 和一键演练/执行归档回滚。
5. **`scripts/validate.py` 与 `scripts/selftest.py`**：独立重扫源目录与归档目录，逐字节复算 SHA-256，校验文件覆盖率、版本链排名不变量、重复组一致性与契约完整性。

## 好效果

已使用包内合成数据集与扩展工单/别名/冲突场景完成本地端到端验证（`python -B scripts/selftest.py` 输出 `SELF-TEST PASS`，所有测试数据均为合成样例，不编造官方评测分数）：

- **落库完整性与字节一致性**：7 份含中文文件名、YAML 头、CSV 数据表、草稿多版本、精确副本及模拟不可读导出的合成文件加上 `metadata.json` 侧车与别名配置全部准确盘点；7 个归档对象经 `rollback_archive.py --verify` 与 `validate.py` 独立复算 SHA-256 100% 一致，源目录字节前后零改动。
- **版本链、去重与别名检索**：准确重建 `notes_v1 -> notes_v2` 版本链并将 `notes_v2_copy` 归入字节重复组而非错误串入版本链；通过 `search_library.py` 检索历史别名 `chen_preprint_old.md` 与项目号 `PROJ-BATTERY-09` 均准确命中对应馆藏条目。
- **冲突处理与边界退化**：校验和不符、不可读文件、空目录（`status: empty`）及缺失输入（`status: error`）均按契约返回诚实状态，无静默漏报。
- **已知限制**：仅面向有限静态快照执行入库与索引，不执行云端实时同步；无文本层的纯扫描图像若运行环境未安装 OCR 工具，将如实标记为文本不可读并保留原始字节归档。

公开作品仓库目录链接见根目录 `GITHUB_URL.txt`：`https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/library/challenge-2bfd9194`。
