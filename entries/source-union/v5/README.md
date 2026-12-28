# 可逆的多库候选表

Python 3.10+ 标准库，离线运行 python union.py example.json，再执行 python -B test.py。合成示例四条输入形成三个候选。a1 和 b1 的标识一致，作者冲突保留双方，单值留空。b2 无 DOI，c1 有不同 DOI，两者不因题名相近被合并。

databases 给来源列表，fields 为投影字段名，records 每条的 id 全局唯一。提供 db、query、原始记录 locator 和 fields，另存源字段对照表。仅 DOI 做有限规范化，作者列表、日期和其他字段仍按精确值对照。candidates 的每个字段保留原值及来源；review 给缺失定位和冲突。程序只产生候选，不判断 DOI 真实、版本一致或独立作品数量。原始快照更新后请重新建立查询记录并核对版本。

python search.py example.json query.json 仅在 B 库的题名或摘要中匹配，groups 组内任一、组间全部，exclude 任一即标排除。测试数据的 b1、b2 均为候选且都缺摘要。python -B test_search.py 复测强制排除与词边界。只支持字符串字段与显式同义词，不展开数据库自带主题词树。中日韩汉字词用子串，其他按词边界，需人工回查。

python overlap.py example.json 演示候选层覆盖，A、B 的交集为一个 DOI，B 独有一条无标识记录，C 独有另一标识。per_source 的 missing 用源记录作分母，列未出现表示缺失计数为零。python -B test_overlap.py 复测额外空库及来源缺口。无稳定 ID 的跨库同文可能虚增独有量，复核后再发布正式统计。
