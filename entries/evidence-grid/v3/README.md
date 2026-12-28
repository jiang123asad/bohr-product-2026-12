# 比较矩阵与来源复查

Python 3.10+ 标准库，无需网络。运行 python grid.py demo.json 以及 python -B test.py。示例两份虚构文档共四格，A 的失败数为零，B 未报告，预期 issues 为空。

documents 保留每份文档原始 ID 与 paragraph_id 对应的原文，fields 是独立定义的必查字段，cells 按文档和字段唯一。reported 需给 value、paragraph_id、quote；not_reported、unclear、inapplicable、conflict 请保持空值并给 reason 以及适用的定位或查找范围。多条件记录先扩展字段名，另存原字段映射。程序仅检查短引是否在该段唯一出现，不能确定其是否支持填写的数值，也不代替受控术语和单位核对。
