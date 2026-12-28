# 可回查的定量表

Python 3.10+ 标准库。无需网络。所有示例均为虚构记录。进入本目录运行

    python -B clean.py rows.json rules.json out01
    python -B test.py

目标目录须不存在。应产生 normalized.csv 七行、changes.json 七条原始记录及规则、review.json 两条待核、manifest.json 两个输入摘要。a 的位置量为 283.15 K，误差幅度仍为 2；e 缺失，f 的 C 未确认含义。b 与 c 虽同值但实验序号不同，保留两行。

每条输入用独立 id，source 与 locator 回指原件，field、unit、raw 保留字符串，其他上下文放在同一对象中。规则按字段别名和单位精确匹配，数字系数用字符串，目标值等于原值乘 scale 加 offset。缺失优先，规则冲突停转。不同缺失定义分批执行。区间用 –、to 或双点号分隔。仅支持正斜率十进制线性或仿射规则，不自动确认物质同义、离群值、合并记录或恢复精度。保留输入原文，逐项核对日志，修正配置后指定新目录重跑。CSV 应作为数据导入，禁用公式解释。
