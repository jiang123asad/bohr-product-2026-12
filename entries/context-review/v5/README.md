# Context Review 1.0

运行需 Python 3.10+ 标准库。自建演示另需 python-docx 1.2.0，运行时不依赖它。无外网调用。使用副本，原稿只读。

    python review.py paper.docx work --spec input.json
    python review.py paper.docx work --spec input.json --config config.json
    python review.py paper.docx work --spec input.json --config config.json --review rows.json
    python -B demo.py

source.json 保留可读文本、正文段号、表格标记、高亮与原生批注。段号从 1 开始，位置为零起始的半开区间。groups.json 中核对段落组及版本。links.json 供锚点复核。config.json 取 demo-record.json 的 config 对象结构；candidates 每项填正式 id、quote，可加 paragraph、anchor、locks。组合项以第一处为引用入口，其余成员按 groups.json 回查。体裁和作者 scope 交给阅读者解释。rows.json 为 result 对应的数组，格式见演示记录。checks.json 的 errors 非空则退出码为 2。

脚本不自动作语义判断。跨段候选按首个可唯一定位的短片段建索引，证据中补齐其他段落。特殊颜色、复杂修订、域代码、旧版 doc、页眉脚注及自定义批注结构要单独核对。不能从高亮数量推算候选数量。

### 开发记录
下载的公开清单含三份案例输入说明和两份共用要求，均已按清单校验。未提供 P01 Word 原件。demo-record.json 只记录自建模拟测试；其中人工设定的预期行用于检查校验器。取得 P01 后先核对题面公布的原件哈希，另存原件摘要、候选配置、实际用到的模型与随机设置、脚本版本、分组、逐项结果、校验与异常，按官方 M02 要求提交该记录。不要把模拟结果当成 P01。
