# 有原文依据的可查询知识图谱

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载，脚本可在本目录单独调用。每个 test_ 文件中含完整的合成输入与预期条件，可复制并改为自己的合法输入。命令行以 UTF-8 JSON 文件为参数，结果输出到标准输出。原始资料和正式数据不随包提供。更换来源或规则需保留版本并重新测试。

## anchors.py

text 按来源和段落设键，schema 每种关系给允许的类型对数组，nodes 与 edges 各含原文短引。示例 r 单向通过。相同类型间的方向仍需人工判读。

    python -B anchors.py input.json
    python -B test_anchors.py

## routes.py

origin 和 target 为节点 ID，depth 为 1 至 6，relations 允许多种关系，context 严格相同，edges 只采用有证据的 confirmed 边。用于小图简单路径，示例返回 A 到 B 到 C。

    python -B routes.py input.json
    python -B test_routes.py

## revision.py

old 和 new 为同类型稳定记录列表，dependencies 为查询至记录 ID 的反向索引。示例输出 Q 需复核。仅作结构差异定位，不能解释撤稿与修订原因。

    python -B revision.py input.json
    python -B test_revision.py
