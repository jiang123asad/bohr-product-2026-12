# 比较矩阵与来源复查

Python 3.10+ 标准库，无需网络。运行 python grid.py demo.json 以及 python -B test.py。示例两份虚构文档共四格，A 的失败数为零，B 未报告，预期 issues 为空。

documents 保留每份文档原始 ID 与 paragraph_id 对应的原文，fields 是独立定义的必查字段，cells 按文档和字段唯一。reported 需给 value、paragraph_id、quote；not_reported、unclear、inapplicable、conflict 请保持空值并给 reason 以及适用的定位或查找范围。多条件记录先扩展字段名，另存原字段映射。程序仅检查短引是否在该段唯一出现，不能确定其是否支持填写的数值，也不代替受控术语和单位核对。

python compare.py arms.json 在标准化后的 arms 数组中逐对检查，示例结构见 test_compare.py 的 d。每行须有 id、条件字段和 evidence 对应的来源。额外条件名填 additional；not_applicable 只填确实不适用的维度及理由，不能用来代替未报告。python -B test_compare.py 可复测。示例条件一致时仅返回可进一步审查，改预算后列为条件不同。程序只检查证据键存在，仍需在真实矩阵中复核位置和含义。

python difference.py arms.json 读取 compare.py 同一结构。每项还需 value、evidence.value、confirmed 为真和非空 confirmation_note。仅在所有必需维度均有可比证据且经独立确认时，返回 descriptive_only。python -B test_difference.py 给出可运行的完整合成例。输入小数建议写字符串，保留来源精度，程序不判断实际授权或统计可合并性。
