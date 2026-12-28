# 可逆的多库候选表

Python 3.10+ 标准库，离线运行 python union.py example.json，再执行 python -B test.py。合成示例四条输入形成三个候选。a1 和 b1 的标识一致，作者冲突保留双方，单值留空。b2 无 DOI，c1 有不同 DOI，两者不因题名相近被合并。

databases 给来源列表，fields 为投影字段名，records 每条的 id 全局唯一。提供 db、query、原始记录 locator 和 fields，另存源字段对照表。仅 DOI 做有限规范化，作者列表、日期和其他字段仍按精确值对照。candidates 的每个字段保留原值及来源；review 给缺失定位和冲突。程序只产生候选，不判断 DOI 真实、版本一致或独立作品数量。原始快照更新后请重新建立查询记录并核对版本。
