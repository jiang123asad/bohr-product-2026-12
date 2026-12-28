# Patent Map 1.0

Python 3.10+ 标准库，离线运行。示例为虚构的 ZZ 号码与光学词组。程序在本地处理已授权的结构化片段。检索前按 SKILL.md 回原件核对并填写清单，不自动连接专利数据库。

    python locate.py demo.json audit.json
    python -B test.py

以 demo.json 为接口示例。records 含记录 ID、来源、授权状态、带 role 的 numbers 和带 field 的 segments。每条号码及片段附 location。按案件另存实际授权、版本、日期与查询说明。仅当 access 为 allowed 才放入获授权内容。queries 中 number 模式给 role 和 value，topic 模式给同义词组列表及可选 fields。结果按查询保留全部记录。示例号码查询 A 匹配公开号、B 仅号码字符串相同；主题返回 A 和 C，B 部分匹配，D 未授权不检索。

字符串归一用于发现候选，不能代替官方号码核验。英文仅词边界匹配，中文为子串，词形变体须显式添加。主题组可能分散在互不相关的字段，必须回查同一技术方案。shared_fields 仅指相同角色的申请号或优先权号出现相同检索键。发布时移除受限原文，仅留许可允许的字段和定位。维护同义词表时同时复跑排除样例，并在日志注明变化。
