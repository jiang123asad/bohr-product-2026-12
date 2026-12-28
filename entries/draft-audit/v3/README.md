# Draft Audit 1.0

Python 3.10+ 标准库，无需联网。SKILL.md 指导写稿。audit.py 辅助核对工作区内容，不自动生成科学结论。最小示例均为合成材料。

    python -B audit.py example
    python -B test.py

打开 example/draft.md 可读到两个章节。ledger.json 把第 2 行的随访结果对应到 source.txt 第 2 行，把第 4 行局限分解到两处证据。脚本应报告 mechanical_checks_passed。用于新任务时把目录更换为包含稿件、证据摘录和台账的独立工作区，行号从 1 起算。sections 是整行匹配的必需标题，preserve 仅放应原样保留的事实。派生值和翻译必须另附计算或映射说明。保存摘录时保留原文件定位，避免把摘录自身当作原始出处。

errors 非空时退出码为 2，review_numeric_lines 是遗漏数值行提示。改动后更新行号并重新复核。复杂表格、单位换算、跨行引用、数值相同但人群不同和原始材料真伪不能靠字符串校验判定。
