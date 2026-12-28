# 有限选项资源账本

Python 3.10+ 标准库，离线运行，无需安装。进入本目录，运行

    python -B plans.py example.json
    python -B test.py

示例为虚构屏幕观察计划。按每四次观察购买一档，准备另计。只有 A.1 通过资源筛查。B.1 触发禁配 R1。C.2 的第九次观察需要第三档，超 6 点和 10 分钟。脚本不读取真实设备状态。

复制 example.json 修改。caps 是可累加的各类上限，每项 tariff 写明来源、每档可容纳的用量 block 及每档全量资源 rates。所有费用按相同币种，数量用原始单位，价格建议写十进制字符串。allowed 保存允许值，exclude 内一条规则的全部字段相同即禁配。plans 内 version 唯一，choices 全列，items 为分项用量。脚本输出原值、档数、费率、余量与失败原因。异常时查看报错行补充原件再跑，不能猜缺失价格。每次修订请保留输入、版本、命令及前后对照。仅适用于独立整档计价、加性成本和人工整理后的完整条目。并行排程与非线性折扣另核。

python booking.py calendar.json 另查单设备时窗。windows 为从同一原点起算的分钟窗口，按时间排序，不重叠，左闭右开。jobs 按固定顺序，各有唯一 id、连续 duration，可选 release 和 due 分别为最早开始与最迟结束。示例仍余 10 分钟总量，却无法放下 view2。执行 python -B test_calendar.py 可核对五种边界。脚本只处理无并行且不允许中断的单资源，前提不符时不得用作否决依据。
