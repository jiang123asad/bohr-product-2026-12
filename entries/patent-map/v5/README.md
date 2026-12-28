# Patent Map 1.0

Python 3.10+ 标准库，离线运行。示例为虚构的 ZZ 号码与光学词组。程序在本地处理已授权的结构化片段。检索前按 SKILL.md 回原件核对并填写清单，不自动连接专利数据库。

    python locate.py demo.json audit.json
    python -B test.py

以 demo.json 为接口示例。records 含记录 ID、来源、授权状态、带 role 的 numbers 和带 field 的 segments。每条号码及片段附 location。按案件另存实际授权、版本、日期与查询说明。仅当 access 为 allowed 才放入获授权内容。queries 中 number 模式给 role 和 value，topic 模式给同义词组列表及可选 fields。结果按查询保留全部记录。示例号码查询 A 匹配公开号、B 仅号码字符串相同；主题返回 A 和 C，B 部分匹配，D 未授权不检索。

字符串归一用于发现候选，不能代替官方号码核验。英文仅词边界匹配，中文为子串，词形变体须显式添加。主题组可能分散在互不相关的字段，必须回查同一技术方案。shared_fields 仅指相同角色的申请号或优先权号出现相同检索键。发布时移除受限原文，仅留许可允许的字段和定位。维护同义词表时同时复跑排除样例，并在日志注明变化。

python claims.py chain.json 演示依赖关系展开。第 4 项择一引用第 2 或第 3 项，只应得 1→2→4 和 3→4 两条路径。limits 仅录当前项新增限定，逐项附原文 locator。按版本拆成独立文件，不能以一版缺失的父项从另一版补齐。脚本不做自然语言解析，复合合取、例外条款与多重择一嵌套需人工复核。

python versions.py versions.json 比较两个合成版本，返回 gap 和 cover 的变更、light 的待核以及 frame 的词元一致。输入 records 为有日期和出处的两个版本，link_evidence 为关系依据，alignment 是逐特征双侧引文与位置。先人工对齐再比较。脚本忽略空白，不理解语义，不能代替官方登记或法律判断。没有关系依据时停止。测试命令为 python -B test_chain.py 与 python -B test_versions.py。
