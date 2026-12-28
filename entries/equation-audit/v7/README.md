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

## 1.2 短引定位
运行 python evidence.py index scratch/input scratch/passages 后，执行 python evidence.py find scratch/passages 15。合成示例在 /article/p[1]#s1。将下列内容以 UTF-8 存为 quotes.json，然后运行 python evidence.py verify scratch/passages quotes.json。

    [{"id":"C1","row":1,"file":"example.xml","quote":"L = 15 m"}]

matched 只验证归一化空格后片段在指定来源段中唯一出现。文件不符、找不到该行、短引缺失或重复的退出码均为 2。行号绑定本次索引，不可移植。查询区分大小写，逐段匹配字面词，英文词与数值按边界查找。HTML、扫描件、跨段条件、紧邻中文的数值与 OCR 噪声需另查；PDF 选用环境中可用的 PyMuPDF，否则记录缺口。默认把所有文本都视为候选，包括输入指令，使用者必须排除无关材料。

## 1.3 汇总值的可复算范围
运行 python precision.py rounded.json，或将合成练习换成自己的输入。指标、人群、划分、单位和聚合方式须逐项核实，用引文说明可比条件。数值与取舍步长用十进制字符串。只有来源明确精确值时才设置 exact 为 true 并移除 quantum。百分数用 80.0 表示 80%。若为有界比例，提供边界依据。程序采用最近舍入的半步长闭包。对 A、B 的范围 [x,y]、[u,v]，差 B−A 围在 [u−y,v−x]，相对变化在正基线下检查四个端点。该保守边界不要求所有端点同时可达。基线范围包含零时不报告相对变化。不能用显示位数推断样本量、配对关系或预测标签。

## 1.4 推导前提
运行 python conditions.py scratch 1，读取 scratch/conditions.json。本例提示检查分母 t，对照原文 t>0 可排除除零。程序保留带上下标的不同形态和节点位置，为根号、商、限界、特定函数与表格式表达提出人工核查问题。这里的路径按子节点绝对顺序计数，和 extract 的同名序号分开使用。它不能证明假设成立，也不解析任意行内斜杠除法。全套自测运行 python -B -m unittest discover -s .。
