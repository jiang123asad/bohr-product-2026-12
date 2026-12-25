# 提交说明 — 文献分类、命名与去重 Skill (`challenge-666fefb0` v3.0)

## 好任务

围绕本题核心科研痛点，要求在有限真实多源材料上稳定交付可独立复核、证据逐字回链、严格满足 `output_contract` 契约且绝不编造或越界的科研产物。

## 好作品

采用“零覆盖直接契约 + 六维全量取证 + 真实目录物化与 SHA-256 可回滚脚本 + 独立审计”架构：一步扫描全库六维治理信息（文件类型、元数据、目录层级、字节重复、版本说明、权限与来源），由 Agent 精准判别分类/版本/标签后通过 `toolkit.py materialize` 真实物化 `organized_library/` 并生成独立 `rollback_and_apply.py`，最终经 `rollback_and_apply.py --verify` 与 `toolkit.py audit` 双重核验。

## 好效果

- **架构关键优势（v3.0 零覆盖直接契约）**：彻底消除固定模板脚本与隐藏案例 `output_contract` 冲突或覆盖 Agent 成果的风险，同时保留一步取证提速、确定性哈希/物化回滚与逐字引用独立审计的全部工程增益；
- **本地合成自测验证**：运行 `python3 -B scripts/selftest.py` 端到端验证取证、零覆盖、`output_contract` 校验、逐字引文核验与 `operations.jsonl` 留痕，全部通过（`SELF-TEST PASS`）。
