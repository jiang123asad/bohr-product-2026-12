# SQLite 统计底稿

Python 3.10+ 标准库即可查库。使用可信的、独立且已完成事务的本地 SQLite 快照。运行 python -B profile_db.py sample.db，运行 python -B test.py 可在临时目录生成并检查六行合成样例。无需网络。

输出 source、sha256、SQLite 版本和 tables。每表给建表语句、行数、各字段声明与实际类型、不同非空值数、NULL 和空白文本数。空白只识别空串和常规空格。重复量为总行数减去按 SQLite 原列分组后的行数，包含主键列，不能据此直接去重。业务去重键必须回到数据字典。出现 WAL 时请获取一致备份，不能强制删除日志。跳过虚拟表，完整扫描适用于题给规模。

python summarize.py measurements.json 按字符串 group 与数值字段分别返回有效 ID、单位、均值、样本标准差、线性插值分位数及 1.5 倍四分位距外的待查编号。零与缺测分开，单个有效值不估计样本标准差。不做单位转换或插补。缺失组标签应另列，不推断组别。执行 python -B test_summary.py 复测。

contrast.py 和 test_contrast.py 使用 SciPy 1.13.0，验证环境为 NumPy 2.2.6。python contrast.py inputs.json 读取 test_contrast.py 中 d 所示字段，x 和 y 均为唯一受试单位编号与值的二元数组。设计填 independent 或 paired，level 为置信水平。成对例 ID 顺序不同，均差为 5/3 mm。python -B test_contrast.py 复测。依赖不可用时保留描述结果并报告缺项。

python family.py tests.json 接收 test_family.py 中 f 结构。planned 列完整族，tests 每项含唯一 id 和原始 p。缺失或重复停止，不丢弃再算。python -B test_family.py 验证并列和回填，例中仅 A 在校正后达 0.05 阈值。此模块仅实现 Holm。
