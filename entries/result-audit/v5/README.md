# 从原始记录复核异常

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载，脚本可在本目录单独调用。每个 test_ 文件中含完整的合成输入与预期条件，可复制并改为自己的合法输入。命令行以 UTF-8 JSON 文件为参数，结果输出到标准输出。原始资料和正式数据不随包提供。更换来源或规则需保留版本并重新测试。

## traces.py

traces 每项给 id、source、响应单位 unit 和有序 xy 对。示例净变化为 2，峰值 4 出现在两个坐标。仅求观测最大值，不替代原方法的峰定义。

    python -B traces.py input.json
    python -B test_traces.py

## pairs.py

rows 每行含 split、metric、units、model、test_ids 和 value。order 给基准再给对照。仅比较同一测试集合的后项减前项；不自动推断独立性。

    python -B pairs.py input.json
    python -B test_pairs.py

## thresholds.py

values 和 rules 按 metric 精确配对，operator 仅支持四种大小比较。若单位不一致需先出示换算依据，basis 标实际来源。

    python -B thresholds.py input.json
    python -B test_thresholds.py

## sensitivity.py

每次输入一个同口径指标的完整数值行，id 唯一。按 batch、channel、unit 分组。mean_shift 是留一后减去原均值，单样本为空。

    python -B sensitivity.py input.json
    python -B test_sensitivity.py
