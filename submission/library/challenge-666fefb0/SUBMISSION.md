# 提交说明 — 文献分类、命名与去重 Skill (`challenge-666fefb0` v2.0)

## 好任务

科研人员本地资料库通常混杂着期刊正式版 PDF、预印本、补充材料、数据集、扫描件以及管理性版本说明，常见三大痛点：
1. **停留在建议层面**：传统 Agent 只在聊天里输出分类建议，没有真正把文件整理进规范目录，无法直接交接使用；
2. **元数据与版本错位**：仅凭文件名猜类别、缺字段时凭空编造作者/年份/DOI，把预印本与正式版、重复下载混为一谈；
3. **操作不可逆、不可核验**：重命名与去重缺少 SHA-256 哈希、操作日志和回滚脚本，遇到加密/损坏/权限受限文件时要么崩溃要么静默跳过。

本题要求围绕“文献分类、标签归一、规范命名、去重与版本区分、批量整理”打造可被 Agent 稳定调用、覆盖六大治理维度（文件类型、元数据字段、目录层级、重复文件、版本差异、权限与来源）且可独立复核与回滚的 Skill。

## 好作品

本作品采用 **“取证级扫描（Forensic Intake）+ 语义分类决策 + 确定性物化与可回滚脚本 + 独立审计（Audit）”** 四阶段混合架构：
- **一步全量取证 (`scripts/intake.py`)**：单次命令扫描 `/input` 全部文件，提取 SHA-256、POSIX 权限、字节重复组、编码与行号缓存（支持 PDF `PyMuPDF`/`pdftotext`/`pypdf` 及扫描件 `pdftoppm`+`tesseract` OCR 回退、DOCX/XLSX/MD/CSV/JSON），并自动解析 `/input/case.json` 中的 `output_contract` 与写入安全检查点；
- **语义理解与六维对齐 (`SKILL.md`)**：由 Agent 基于真实正文和管理版本说明完成分类、受控标签归一、版本主从判定与原文逐字证据定位，严禁凭文件名猜测或补造缺失字段；
- **真实目录物化与可逆回滚 (`scripts/run.py`)**：在不修改 `/input` 原件的前提下，将可读文件真实整理写入 `/app/output/organized_library/`（正式主本入分类目录，重复/预印本/旧版入 `_archive_versions/`，不可读/加密/权限受限项进入 `skipped_or_quarantined` 恢复台账），同步生成独立可执行的 `rollback_and_apply.py`（支持 `--verify` 与 `--rollback`）、`manifest_6dim.csv`、`rename_map.csv`、`duplicates_versions.csv`、`taxonomy.json`、`operations.jsonl` 与完整 `result.json`；
- **独立闭环审计 (`scripts/validate.py`)**：独立核验 `case_id`、`output_contract` 全字段类型、命名无冲突、去重无环、逐字引用锚点以及 `rollback_and_apply.py --verify` 字节哈希一致性。

## 好效果

- **相比基础 Agent 的结构性增益**：基础 Agent 需多轮零散调用命令行，容易遗漏隐藏文件或权限/哈希信息、漏填 `output_contract` 字段或仅输出文字建议；加载本 Skill 后，1 步完成全量取证、1 步完成真实目录物化与哈希校验、1 步完成独立审计，显著降低调用轮次并消除静默遗漏与不可逆风险。
- **相比旧版 v1.0 的关键升级**：从“只输出重命名计划、不物化目录、浅层关键词猜类别”升级为“真实文件内容读取 + 六维台账完备 + 真实 `organized_library/` 物化 + 独立可执行 `rollback_and_apply.py` + `output_contract` 全量映射 + 逐字引用审计”。
- **本地合成自测验证**：运行 `python3 -B scripts/selftest.py` 覆盖正式版/字节重复/预印本/版本说明与回滚验证，全部通过（`SELF-TEST PASS`），严格区分合成自测与平台隐藏案例成绩，不虚构任何官方分数。
