# 断言证据绑定

Python 3.10+ 标准库，无网络依赖。运行

    python -B demo.py example
    python -B bind.py example/plan.json
    python -B test.py

example 必须是新目录。demo.py 生成五段虚构场景与二十条样例。预期 records 为二十条，review 为空。例如第一段第三分句是明确否定，第四分句是假设，不把两者合并。

真实运行时重建 plan.json，不要沿用样例值。sources 的键指向同目录内 UTF-8 快照，记录 file、version、实际元数据。relations 是当次受控关系到含义的映射。claims 每行一个 id 与主体、关系、客体、断言、qualifiers 条件对象、polarity 极性、basis 依据、confidence_reason 和 evidence。依据可为 direct、derived 或 hypothesis。证据给 doc、locator、quote。多个相同片段时另给 start，按原始换行的 Unicode 字符从 0 数。每次改源重跑并保存旧版本。输出 local_id 为本地内容摘要，变更标识、来源或证据后可能变化。review 记录不当成通过项。脚本只检查结构与引文，不判断论文真伪、语义蕴含或外部标识状态。
