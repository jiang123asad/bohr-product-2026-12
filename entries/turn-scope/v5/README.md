# 局部编辑守卫

将本目录作为 Skill 加载。自然写作可单独执行 SKILL.md。机械检查用 Python 3.10+ 标准库，离线、无安装。运行 python -B test.py 可复测自建的中文局部清稿与用途切换，预期打印 PASS。

    python -B guard.py task.json base.txt delivered.txt

每个交付件单独调用。输入为 UTF-8，不改换行。task.json 的 sha256 为已确认版本字节摘要，需在编辑前独立保存。action 可选 quote、translate、explain、judge、draft、edit 或 clarify。edit 用 allowed 列出授权片段的零起始左闭右开 Unicode 字符区间，patches 为按原文坐标升序的不重叠三元组，第三项为替换内容。protected 只登记需原样保留的片段。clarify 的 artifact 表示是否已经产生猜测稿。输出含源与交付快照摘要、review 异常，异常时返回 2。测试中 a 是原稿，k 是计划，b 是局部清稿，预期 review 为空。

同案按轮次与交付件另存源文件、请求短引及定位、动作、授权边界、快照和比较结果。工具只验证提交给它的文本，授权区间要独立从请求划定，不能从成稿反推。问句标点不能证明问题必要，译文和解释必须另做语义检查。不可将不同版本、自动换行或 Word 修订层混为同一文本。
