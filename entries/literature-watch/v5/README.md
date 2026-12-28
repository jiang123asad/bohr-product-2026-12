# 离线入库事件回放

Python 3.10+ 标准库。示例虚构，不连接数据库。运行 python -B watch.py example.json，随后 python -B test.py。示例 1 为迟到首见，2 为同版本跨库重复，3 为更正，4 恰属下一窗。草案应仅含 1 和 3。

previous.through 是上次成功截止水位，until 是本次排他上界，时间含时区。lookback_hours 给回扫长度。expected 和 complete 按来源记录全量与确认完整的快照。items 逐行保留唯一 row、来源和定位、入库时间、已核 DOI 或来源内稳定号、版本、事件类型、纳排决定及理由。历史事件键是规范标识、版本、事件类型组成的 JSON 数组字符串。预印本关系可附 related 和 relation_evidence，保留原标识。未定时写 review。补抓期前的漏项需要加长回扫另查。

输出 rows 可回放，candidate_digest 为本地草案，next_state 为待采用状态。确认草案已可靠保存后才将 next_state 作为下一次 previous；不能将事件登记视为消息投递。出现 hold 先核原件和缺源，再以旧水位重跑。跨 ID 实体消歧和学科判断由使用者按证据完成。
