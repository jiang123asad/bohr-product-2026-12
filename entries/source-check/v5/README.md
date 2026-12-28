# 双侧引文回查

Python 3.10+ 标准库，无需安装或网络。运行

    python -B review.py example.json
    python -B test.py

合成例 paper.txt 声称因果，R.txt 只给观察关联。example.json 给出审查者的部分支持判断和保守替换，脚本应返回 f1 通过机械检查，review 为空。判定来自读者，脚本只复查证据与记录。

新任务在独立目录保存获授权的 UTF-8 文本快照及计划，snapshots 把文档 ID 映射到相对文件。每条 finding 含原句 claim 和零到多条 evidence，逐处列 doc、原件 locator、从 1 开始的闭合行范围 start 和 end、逐字片段 quote。重复引文应缩窄行范围或扩大引文。必填审查项、原因、严重度、判定与动作，通过项动作写明保留的内容。内部标签 supports、partial、contradicts、unknown、suggestion 分别对应支持、部分支持、矛盾、未知、建议。输出哈希绑定快照，非零退出时先核验文件版本与偏移量，再重跑。保留原始表格图像以核 OCR。脚本不联网，不自动判断文献真伪或统计是否正确。

python -B coverage.py example.json checklist.json 对账，python -B test_coverage.py 回归。示例覆盖两项，版本信息在 deferred，其他列表为空。清单 required 独立从任务提取，每项一次，checks 用 ids 关联发现。partial 表示只读到部分范围，unavailable 表示不可查，两者都需 next_step。运行结果只说明记录一致性，不能验证初始范围是否漏抄或核查是否充分。

python -B alignment.py pairs.json 输出来源 R 对 f1 的强度差异与研究对象缺口。python -B test_alignment.py 复测。键为原子断言和来源 ID 的二元组，locator 锚定原文。asserted 和 reported 用人工核准的非空字符串表示同口径类别。对数值先统一单位并另行复算，禁止自动采用近似字符串。编码相同只说明没有检出编码差异，不足以判定科学支持。
