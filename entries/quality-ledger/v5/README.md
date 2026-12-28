# 逐项研究质量评价

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载，脚本可在本目录单独调用。每个 test_ 文件中含完整的合成输入与预期条件，可复制并改为自己的合法输入。命令行以 UTF-8 JSON 文件为参数，结果输出到标准输出。原始资料和正式数据不随包提供。更换来源或规则需保留版本并重新测试。

## ratings.py

sources 为文档到位置和原文的映射，rubric 给检查项及合法等级。ratings 每项给 reason、impact 和证据，unknown 给 next。示例中一条未知不构成漏项。

    python -B ratings.py input.json
    python -B test_ratings.py

## domains.py

domains 为领域表，items 给 id、domain、grade、critical，concerns 是关注的等级集合。示例三项中两项适用，一项可评。单篇运行，不替代量表汇总。

    python -B domains.py input.json
    python -B test_domains.py

## second_pass.py

first 与 second 为两次检查的行数组，按 paper 和 item 对齐。示例同一等级定位有变动会输出 location。差异需回原件人工处理。

    python -B second_pass.py input.json
    python -B test_second_pass.py
