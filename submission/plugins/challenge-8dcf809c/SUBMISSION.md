# SUBMISSION — Shared Screening Desk（课题组协作插件）

作品：`shared-screening-desk` 插件 + Skill，challenge-8dcf809c（2026-12 月度赛，
科研协作插件）。所有示例均为合成数据，**不是正式案例答案**。

## 好任务

### 真实困难

两个人（或三个人）独立筛同一批文献时，真正的协作成本不在“各自看完”，而在
**看完之后如何合并**：

- 两份表按不同顺序、不同字段名记录，逐行对表容易漏；
- 意见不一致的往往只是少数，但为了找出这几条，要把整张表重新过一遍；
- 讨论时只看得到“include/exclude”，看不到对方当时写的理由，容易重复追问；
- 一方改了队列（补了摘要、删了重复、调整了纳排），另一方的旧判断还在表里，
  没人知道它已经过期；
- 会议决定记在聊天记录里，过两周无法回答“这篇为什么最终纳入、是谁定的”；
- 各自的本机笔记里可能有合作者姓名、未发表数据或凭据，合并时最容易一并泄露。

这个环节值得做成插件，因为它有固定的输入（队列 + 每人一份判断）、固定的冲突
（按记录编号合并）、固定的治理需求（角色、版本、审计），而且结果可以被第三方
逐条核对。一次性的对话可以“帮忙对一下”，但无法稳定回答“这条是谁在哪个版本上
投的、为什么被推翻、最终谁拍的板”。

### 为什么是插件而不是共享表格

共享表格解决的是“看到同一份数据”，解决不了：

- 角色边界：谁能改最终决定、谁只能投票；
- 版本边界：队列改了以后旧票是否还算数；
- 隐私边界：私人笔记是否会被合并进共享表；
- 审计边界：谁在什么时候改了什么，能否验证日志没有被改。

插件把这些问题固化成可执行规则：`queue_version` 不一致的票自动标 stale；
`private_note` 永不导出；`final_decisions.json` 只由 owner/adjudicator 的合并
产生；每个动作写入 hash chain。共享表格仍然可以作为“投票入口”，插件负责
“合并、对账、留痕”。

## 好作品

### 怎么用

```bash
# 1. 默认 dry-run：adjudicator 合并两份票，输出冲突清单
python scripts/run.py --input /input/case.json --task /input/task.md \
  --out /app/output --dry-run --actor chen

# 2. 人工看冲突清单
#    /app/output/artifacts/conflict_worksheet.md
#    /app/output/artifacts/conflicts.csv

# 3. 开会后写 adjudication.json（带当前 queue_version），再跑一次
python scripts/run.py --input /input/case.json --out /app/output --dry-run --actor chen

# 4. 写 workspace/output 并追加审计日志
python scripts/run.py --input /input/case.json --out /app/output --no-dry-run --actor chen

# 5. 验证审计链
python scripts/run.py --input /input/case.json --out /app/output \
  --dry-run --command verify-audit --actor chen

# 6. 独立校验
python scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json

# 7. 合成自测
python scripts/selftest.py
```

### 角色与权限

| 角色 | 读队列 | 投票 | 合并 | 仲裁 | 追加审计 |
|---|---|---|---|---|---|
| `owner` | 是 | 是 | 是 | 是 | 是 |
| `adjudicator` | 是 | 仅当 `adjudicator_may_vote` | 是 | 是 | 是 |
| `screener` | 是 | 只能写自己的票 | 否 | 否 | 否 |
| `observer` | 是 | 否 | 否 | 否 | 否 |

角色不是写死在文档里：`screening_desk.execute` 在加载票之前检查
`request.actor_id` 的 capability。screener 运行 merge 会得到
`status: error`、`permission_denied`，不会读到票，也不会产生 artifact。

### 冲突处理

每条记录按 `record_id` 合并：

- 所有 current votes 一致 → `consensus`，写入最终决定；
- 不一致 → `conflict`，`final_decision: null`，只出现在冲突清单；
- 少于 `min_votes` → `needs_votes`；
- 有有效仲裁 → `adjudicated`，记录 `decided_by`/`decided_at`/rationale。

不做多数票。课题组的策略是 unanimous；分歧必须由人开会解决，插件只负责把
“需要讨论的少数记录”和双方理由摆在一起。

### 版本与 stale 票

每份票带 `queue_version`，可选 `queue_fingerprint`。队列改版后：

- 旧版本的票全部标 `stale`，从 quorum/consensus 中排除；
- `decisions[].stale_votes` 点名是谁的票过期；
- `counts.stale_votes` 计数；
- 结果 `status: partial`，提示重新投票。

这正面回答题目里的“一方改了数据，另一方怎样拿到这些信息”：不是靠群聊里说一句
“我改了”，而是让旧票在合并时自动失效并被点名。

### 隐私

- `private_note` 只用于计数和运行结束的 canary 检查，随后在内存中丢弃；不写进
  `result.json`、artifact、report 或 audit log。`private_note_fields_exported`
  恒为 0。
- 共享 `rationale` 里的凭据模式（`sk-...`、`ghp_...`、`AKIA...`、私钥块、
  密码赋值）替换为 `[REDACTED]`，并记 `secret_redacted` critical。
- 共享理由里的本机绝对路径替换为 `[LOCAL_PATH]`；artifact 里的 workspace 路径
  替换为 `${WORKSPACE}`。
- 运行结束做 canary 检查：任何 private note 文本出现在输出中，直接把运行标为
  `status: error`，而不是“警告一下继续”。
- 不读取 `.env`、`id_rsa`、`credentials.json`、`secrets.json`、`*.pem`、`*.key`。

### 审计日志

每个事件：

```json
{"seq": 1, "at": "...", "actor": "chen", "role": "adjudicator",
 "action": "merge_started", "target": "queue:v3", "detail": {...},
 "prev_hash": "000...", "hash": "..."}
```

`hash = SHA-256(prev_hash + "\n" + canonical_json(event without hash))`，首条
`prev_hash` 为 64 个 0。追加前先验证旧链；链断则不追加、`status: partial`。
写模式用 `audit/.audit.lock` 单写者锁 + `fsync`；dry-run 只返回
`audit.preview.jsonl`。

### 插件形态

```
plugin/manifest.json        安装契约：id、version、roles、permissions、scope
plugin/entrypoint.py        stdio JSON 协议；--self-check
plugin/screening_desk.py    沙箱、角色、合并、协议、审计、报告
scripts/run.py              宿主适配器：/input -> 插件 -> /app/output
scripts/validate.py         独立校验（不 import 插件核心）
scripts/selftest.py         合成端到端测试
```

插件不依赖宿主路径；它接收绝对 `workspace.root` 和相对文件名，返回 artifact
内容和元数据。可以在科学空间本地任务、终端或 CI 中运行。

## 好效果

**没有运行平台正式案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| `scripts/selftest.py` | `SELF-TEST PASS`，58 项检查全部通过 |
| 合成 7 条记录 / 13 张票 / 2 位 screener | 3 consensus，3 conflict（R002/R003/R006），1 needs_votes（R007） |
| 冲突清单 | 列出 3 条冲突的标题、摘要节选、双方 decision/reason/rationale、空白决定行 |
| 角色边界 | screener 运行 merge -> `permission_denied`，0 artifact；未知 actor -> `unknown_actor` |
| stale 票 | Bob 的 `queue_version` 改为 v2 后，7 张票全部 stale，R001 掉到 `needs_votes` |
| 仲裁 | `adjudication.json` 解决 R003 -> `adjudicated/include`，冲突降为 2 |
| stale 仲裁 | 旧 `queue_version` 的仲裁被忽略并报告 |
| 隐私 | `PRIVATE_NOTE_CANARY_ALICE_9f2c`、`SYNTHETIC_PLACEHOLDER_9f2c`、一个本机绝对路径均未出现在任何输出 |
| 凭据 | Bob 的 synthetic credential canary 被 redact，`secret_redacted` critical |
| dry-run | `permissions.used == ["files.read"]`，workspace 输入不变 |
| 写模式 | 写入 `output/` 并追加 `audit/audit-log.jsonl`；`files.write` + `audit.append` |
| 审计验证 | `verify-audit` 通过；篡改一条事件后 `integrity.ok=false`，`status: error` |
| 确定性 | 两次 dry-run 的 `result.json` 与冲突清单字节一致 |
| 独立校验 | `validate.py` 退出 0，`ok: true`，0 errors，0 warnings |
| 空队列 | `status: empty`，无编造决定 |
| 非法 JSON | `status: error`，带错误码与行号 |
| 路径穿越 | `../outside-votes` -> `permission_denied`，外部文件未读 |
| 敏感文件 | `.env` 作为 group 文件 -> `permission_denied`，内容未回显 |
| 全票一致 | 2 条记录均 consensus -> `status: ok`，0 conflict |
| 无网络 | 插件源码无 socket/urllib/requests/http.client 导入 |

这些是工程可复现结果，不是平台评分。合成 fixture 的 DOI、作者、机构、私人笔记
均为虚构。

### 尚未完成的“真实协作”证据

本题评分中「真实使用与科研收益」占 40 分，明确要求**至少一位实际合作者**用插件
完成自己那一步，并留下脱敏批注、修订记录或共同产物；如果协作全由作者模拟，该项
得 0 分。**本包没有附带真实合作者的运行记录**，因此不能声称这部分得分。

当前能提供的是：

- 一个可复现的双人筛选合成案例（`examples/`）；
- 一个可安装的插件、角色/权限/审计/隐私的实现；
- 58 项合成自测，覆盖冲突、stale、仲裁、角色拒绝、隐私、审计篡改。

正式提交前，应邀请一位真实合作者：

1. 用 `votes/<member>.json` 独立筛一批真实（脱敏）文献；
2. 保留其投票文件、批注和 `conflict_worksheet.md`；
3. 开一次会，写 `adjudication.json`，保留会议记录；
4. 记录原做法（逐行对表/群聊追问）耗时与插件运行 + 复核耗时。

没有这些材料，不应把合成结果写成真实协作收益。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 常见做法是“读两份表，凭语义合并”，容易：

- 把同名但不同记录的行合并，或漏掉只在一边出现的记录；
- 不检查队列版本，把已过期的票算进 consensus；
- 把双方 private note 原样写进汇总；
- 不加区分地让 screener 改最终决定；
- 不留下可验证的“谁在何时改了什么”。

本插件把这些变成确定性规则：按 `record_id` 覆盖、版本不符即 stale、private note
永不序列化、角色 capability 先于读取票、每个动作进 hash chain。以上差异在合成例
上可复现，但在正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 插件：`plugin/manifest.json`、`plugin/entrypoint.py`、
  `plugin/screening_desk.py`
- 宿主适配：`scripts/run.py`
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、
  `references/failure-modes.md`
- 示例：`examples/`（合成，明确标注）
- 版本：1.0.0；Python 3.10+，仅标准库；无网络、无凭据、无服务器

### 已知限制

- 未在玻尔科学空间 2026.12 桌面客户端内安装验证；目标入口是本地任务 + stdio
  协议，客户端 DSH bundle 仍需按官方兼容清单二次封装并在另一台机器复测。
- 一次只处理一个队列和一个 votes 目录；不做跨设备同步、数据库或服务端。
- 只接受 JSON 投票文件，不解析 Excel/CSV/Zotero 导出。
- 只实现 unanimous consensus；多数票/加权投票未实现，需仲裁人。
- Cohen's kappa 是描述性统计，不是筛选正确率；小样本会标注“descriptive only”。
- `private_note` 永不导出，因此仲裁人看不到；需要共享的理由必须写进
  `rationale`。
- 审计链能发现误改和简单篡改，不能防住从 genesis 重算整条链的恶意写者。
- 插件不验证“票确实是某个成员投的”；身份由宿主/账号层保证。
- 无官方分数、无真实合作者研究、无“已用于某篇论文”的声称。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/plugins/challenge-8dcf809c
