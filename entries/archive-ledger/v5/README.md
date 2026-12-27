# Archive Ledger 1.0

离线 Python 3.10+。文本归档、SQLite 索引与测试仅用标准库。PDF 文本提取可选 PyMuPDF，DOCX 文段与表格可选 python-docx。缺库、空扫描件和未支持格式保留字节并标为索引缺口。无网络调用。只处理可信目录中允许复制和建索引的材料。索引也包含原文，不应超范围共享。

在包目录执行演示。工作目录需可写，正式任务把所有相对位置换成实际路径。

    python -B vault.py store example demo-archive plan.json
    python -B vault.py verify demo-archive example
    python -B vault.py search demo-archive 48
    python -B vault.py restore demo-archive demo-recovered
    python -B test_vault.py

示例输入为两条人工读数及修订说明。示例结果为三份文件、三个哈希、无异常。查询 48 返回 corrected.csv 的 L2 行，可由 manifest.json 回查原名。恢复后核对三份文件。再次运行选择新目的地，避免覆盖。输出详见 library、manifest.json、families.json、crosswalk.csv、tree.txt、operations.jsonl、summary.json、exceptions.json、index.sqlite。校验或落库异常退出码为 2。查询语法为 search 库目录 词1 词2，同一段落同时含两个词，使用 Unicode 规范化和大小写折叠。

映射键用源相对路径，target 为 library 下的新路径，未列出者保留原名。可填 sha256 锁定来源；metadata 与 version 必须有 evidence。family 仅分组，不按路径排序推断修订顺序。身份匹配以文件字节为准；近重复、缺失附件、夹杂 OCR 或来源冲突需回原件。脚本不自动判定业务授权，不还原系统 ACL、时间属性、空目录与软链接。verify 检查清单对应字节，不能证明清单本身无篡改，请另存可信原始清单及哈希。归档时避免并发写入。若失败，保留日志，排除冲突后用全新目录重跑。
