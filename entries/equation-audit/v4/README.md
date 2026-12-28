# Equation Audit · 1.0

适合在论文阅读中追查分式、上下标和报告数值。Python 3.10+ 标准库，离线运行。将目录作为 Skill 安装，按 SKILL.md 指定输入与输出。也可在包目录运行下列最小示例。

    python -B example_source.py scratch/input
    python -B extract.py scratch/input scratch
    python -B replay.py example.json
    python -B test_audit.py

示例来自合成的 example.xml。目录 scratch 中 catalog.tsv 列出 e1，候选式为 `{v}_{avg} = \frac{L}{t}`。打开 equations.jsonl 一行可回查编号、上下文、结构树、符号和警告。example.xml#s1 给 L = 15 m、t = 4 s 且 t 正。式 e1 定义平均速率。代入得 3.75 m/s，逆乘 4 s 还原 15 m。报告值 3.8 的差为 −0.05 m/s，位于最末显示位半单位边界，若需判定唯一舍入结果还要查舍入约定。时间为零时无定义。

台账按依赖顺序列出 given、+、-、*、/ 或 sqrt，每步必须提供来源。单位向量依次为 m、kg、s、A、K、mol、cd 的指数，先手动统一到一致单位。reported 和 abs_tolerance 采用结果单位。支持十进制算术与整数量纲，脚本不检查引用真假、模型适用性或量纲相同但物理含义不同的量。异常会终止，由使用者保留失败位置并补交已核实部分。

XML 工具仅处理 Presentation MathML 常用元素，结构不明者看 review 并回查原节点。禁用含实体声明的文档，短上下文截到 1300 字符，需回原文件核对。扫描结果不是完整论文答案。更改转换规则时先增加对应的最小节点测试，再做来源和显示核对。

## 1.1 跨文件核对
在 extract.py 生成目录后运行 python align.py scratch publisher-source.xml source-formulas.xml，末两参数也可指定其他相对文件名。程序先查 ID 相同的原式，在没有同 ID 时才提出结构候选。保留行号、候选集合、状态及首个差异，不将重复结构自动定为同一公式。结构比较忽略纯间隔、单子节点空包装和注释层，仅保留部分呈现属性。两式的物理语义、作用域及代数等价仍需核对。python -B test_align.py 会在临时目录创建两份模拟材料并测试五种情况。
