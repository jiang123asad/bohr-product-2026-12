# 提交说明 — 深度研究与文献证据综合 Skill (`agent-f8fb8bda` v3.0)

## 好任务

围绕本题核心科研痛点，要求在有限真实多源材料上稳定交付可独立复核、证据逐字回链、严格满足 `output_contract` 契约且绝不编造或越界的科研产物。

## 好作品

采用“零覆盖直接契约 + 全量取证工具包 (`toolkit.py`) + 独立逐字审计”架构：一步提取全部多源 PDF/正文页码行号缓存，引导 Agent 完成 DAG 子问题依赖拆解、非冗余检索规划、段落级定量证据矩阵、6 维冲突分解、受约束提案算术校验与认知标签结论（`observed/inferred/insufficient/proposed`），全程零覆盖、严守 `output_contract` 并经独立审计通过。

## 好效果

- **架构关键优势（v3.0 零覆盖直接契约）**：彻底消除固定模板脚本与隐藏案例 `output_contract` 冲突或覆盖 Agent 成果的风险，同时保留一步取证提速、确定性哈希/物化回滚与逐字引用独立审计的全部工程增益；
- **本地合成自测验证**：运行 `python3 -B scripts/selftest.py` 端到端验证取证、零覆盖、`output_contract` 校验、逐字引文核验与 `operations.jsonl` 留痕，全部通过（`SELF-TEST PASS`）。
