# 断言证据绑定

Python 3.10+ 标准库，无网络依赖。运行

    python -B demo.py example
    python -B bind.py example/plan.json
    python -B test.py

example 必须是新目录。demo.py 生成五段虚构场景与二十条样例。预期 records 为二十条，review 为空。例如第一段第三分句是明确否定，第四分句是假设，不把两者合并。

真实运行时重建 plan.json，不要沿用样例值。sources 的键指向同目录内 UTF-8 快照，记录 file、version、实际元数据。relations 是当次受控关系到含义的映射。claims 每行一个 id 与主体、关系、客体、断言、qualifiers 条件对象、polarity 极性、basis 依据、confidence_reason 和 evidence。依据可为 direct、derived 或 hypothesis。证据给 doc、locator、quote。多个相同片段时另给 start，按原始换行的 Unicode 字符从 0 数。每次改源重跑并保存旧版本。输出 local_id 为本地内容摘要，变更标识、来源或证据后可能变化。review 记录不当成通过项。脚本只检查结构与引文，不判断论文真伪、语义蕴含或外部标识状态。

python link_claims.py bound.json 对 bind.py 输出的 records 做成对比较。使用原生 UTF-8 保存 JSON。python -B test_claim_links.py 覆盖七种情形。示例同一三元组由肯定变否定时得到 opposite polarity，换场景则是 different conditions。脚本使用完全匹配，组内成对比较为二次复杂度，超大集合先按三元组分桶。标签仅供复核，未自动删除或确认逻辑矛盾。

python -B replay_atoms.py example bound.json 读取快照根目录和实际导出的绑定文件。python -B test_replay.py 运行合成自检。示例 checked 为 20，errors 为空。若报告 revision mismatch，请核对文件编码、换行和版本，不能只重写摘要。此工具核验绑定文件与当前快照的一致性，不提供签名认证，也不能知道未曾登记的遗漏。
