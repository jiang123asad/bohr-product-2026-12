# SUBMISSION — Bib Hygiene（个人科研插件）

作品：`bib-hygiene` 插件 + Skill，challenge-cc48cba0（2026-12 月度赛，个人科研插件）。
所有示例均为合成数据，**不是正式案例答案**。

## 好任务

### 真实困难

参考文献的“最后一公里”不是找文献，而是把已经读过的文献变成一份不会在投稿时
出错的 `.bib`。从 Zotero、Google Scholar、期刊页面分别导出的条目经常出现：

- 同一篇论文的正式版和预印本各占一行，DOI 一个有一个没有；
- 引用键重复、以数字开头、带空格或中文，BibTeX 能读但部分模板/协作工具不能；
- 作者字段写成 `et al.`，投稿系统要求完整作者列表；
- 页码用单连字符，期刊模板要求 `--`；
- `file` 字段带着本机绝对路径，`annote` 字段带着私人批注，分享 `.bib` 时一并泄露；
- 正文 `\cite{...}` 的键在库里不存在，或库里的条目从未被引用；
- DOI 看起来像 DOI，实际少一段，编译不报错但链接打不开。

这些错误的共同点是：**单看每条都不致命，合起来会让“引用可核对”这件事失效**。
人工逐条对照 `.bib`、`.tex` 和 PDF 很花时间，而且下一次导出又会重来。把这一步做成
可重复调用的插件，比每次临时让 Agent “帮我看看参考文献”更可靠：规则固定、每条
发现都有 locator、每次运行结果可复现。

### 为什么是插件而不是一次性的对话

- 触发固定：每次导出 `.bib` 后运行一次，输入输出契约不变。
- 可核对：每条 issue 带 `source`、`locator`、`severity`、`auto_fixed`。
- 可恢复：原始 `.bib`/`.tex` 永不修改，干净副本、key map、补丁副本都在
  `artifacts/` 下。
- 可约束：只读声明的 workspace，只写 `output/`，dry-run 默认不写，无网络。
- 可回归：合成 fixture + 59 项自测 + 独立 validator，改规则后能立刻发现回归。

## 好作品

### 怎么用

```bash
# 1. 默认 dry-run：只读输入，在 /app/output 生成结果
python scripts/run.py --input /input/case.json --task /input/task.md \
  --out /app/output --dry-run

# 2. 人工看报告
#    /app/output/artifacts/hygiene_report.md
#    /app/output/artifacts/key_map.json

# 3. 需要写回 workspace/output 时
python scripts/run.py --input /input/case.json --out /app/output --no-dry-run

# 4. 独立复核
python scripts/validate.py --input /input/case.json \
  --result /app/output/result.json --report /app/output/validation.json

# 5. 合成自测
python scripts/selftest.py
```

### 关键设计

- **沙箱而不是口头承诺**：`files.read` 只允许 `${workspace}/**/*.bib` 和
  `*.tex`；拒绝绝对路径、`..`、symlink、非目标后缀，以及 `.env`、`id_rsa`、
  `credentials.json`、`*.pem` 等凭据类文件名。`files.write` 只允许
  `${workspace}/output/**`，dry-run 下直接抛 `PermissionDenied`。
- **保守去重**：只有 DOI 完全相同，或“规范化标题 + 年份 + 第一作者姓”完全相同才
  自动合并；标题相似度 0.92 以上但无精确标识的只报 `probable_duplicate`，不合并。
  合并保留 canonical 和 `merged_from`，字段冲突逐条列出。
- **保守改键**：可移植且唯一的键原样保留；只改不安全键、重复键、被合并条目的键。
  每次改键都写入 `key_map.json`，并只改 `.tex` 的副本，保留命令名、可选参数和
  空白。重复键指向不同作品时，明确报告“引用有歧义”，不猜作者指的是哪一篇。
- **可解释的字段审计**：按条目类型检查必需字段；DOI 只做本地语法检查，不联网
  补全；`et al.`、单连字符页码、缺年份、私有字段、绝对路径、凭据串分别有
  severity 和 locator。
- **隐私默认开启**：`file`、`annote`、`owner`、`timestamp` 等字段从干净副本移除；
  凭据模式（`sk-...`、`ghp_...`、`AKIA...`、私钥块、URL 账号密码）redact；输出里
  的 workspace 绝对路径替换成 `${WORKSPACE}`。
- **失败诚实**：空库 `status: empty`；输入缺失 `status: error`；单条解析失败仍
  修其余条目并 `status: partial`；无 `.tex` 时跳过引用检查并写进 `missing` /
  `uncertainty`；不补造 DOI、年份、作者或文献。
- **确定性与幂等**：同一输入两次运行 `result.json` 字节一致；对
  `library.clean.bib` + `manuscript.patched.tex` 再跑一次，`key_map` 为空且两个
  产物字节不变。

### 插件形态

```
plugin/manifest.json   安装契约：id、version、entrypoint、权限、scope、限额
plugin/entrypoint.py   stdio JSON 协议；--self-check
plugin/bibhygiene.py   解析、沙箱、去重、改键、引用补丁、报告
scripts/run.py         宿主适配器：/input -> 插件 -> /app/output
scripts/validate.py    独立校验（不 import 插件解析器）
scripts/selftest.py    合成端到端测试
```

插件不依赖 `/input`、`/app/output` 这些宿主路径；它只接收绝对
`workspace.root` 和相对文件名，返回 artifact 内容与元数据。因此同一份插件可以
在科学空间本地任务、终端或 CI 里运行。

### 权限与 dry-run

| 权限 | 范围 | 执行点 |
|---|---|---|
| `files.read` | `${workspace}/**/*.bib`, `${workspace}/**/*.tex` | `Sandbox._read_path`：绝对路径/`..`/symlink/后缀/凭据名全部拒绝 |
| `files.write` | `${workspace}/output/**` | `Sandbox._write_path`：dry-run 拒绝；只允许 `.bib/.tex/.json/.md/.csv/.txt` |
| `network` | 无 | 插件不 import 任何网络模块 |

`result.json` 把插件权限（`permissions.used`）和宿主写 `/app/output` 的权限
（`permissions.host_used`）分开，避免把宿主写盘算成插件越权。

## 好效果

**没有运行平台正式案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| `scripts/selftest.py` | `SELF-TEST PASS`，59 项检查全部通过 |
| 合成 7 条输入 | 解析 7 条，输出 6 条，合并 1 组（`Smith2021 -> smith2021green`），改键 2 个 |
| 引用补丁 | `\citet{Smith2021}` -> `\citet{smith2021green}`；`\cite{2020wang}` -> `\cite{wang2020aira}`；`missing2024` 保持未解析 |
| 私有字段 | `file` / `annote` 从干净库移除；合成 `sk-...` 串被 redact，未出现在任何输出 |
| dry-run | `permissions.used == ["files.read"]`，workspace 输入 SHA-256 不变，未创建 `workspace/output` |
| 真实模式 | 写入 `workspace/output/`；输入 SHA-256 仍不变；`files.write` 出现在 used |
| 确定性 | 两次 dry-run 的 `result.json` 字节一致 |
| 幂等性 | 对干净产物再跑一次：`key_map == {}`，`library.clean.bib` 与 `manuscript.patched.tex` 字节一致 |
| 独立校验 | `validate.py` 退出 0，`ok: true`，0 errors，0 warnings |
| 路径穿越 | `../outside.bib` -> `status: error`，外部 canary 未出现在结果 |
| 敏感文件 | `.env` -> `status: error`，内容未回显 |
| 空库 | `status: empty`，无编造 artifact |
| 全文件损坏 | `status: error`，报告 parse 错误，不假装 `ok` |
| 重复键不同作品 | `critical duplicate_key_input`，干净库键唯一 |
| 缺 `.tex` | 仍产出干净库；`missing` 记录文件；无 patched `.tex`；不崩溃 |
| `prune_uncited` | 输出 1 条，`pruned_entries=5`，validator 仍通过 |
| 输出契约 | `output_contract` 原样保留；未知键 `null` + `unmapped` |
| 无网络 | 插件源码无 socket/urllib/requests/http.client 导入 |

这些是工程可复现结果，不是平台评分。合成 fixture 的 DOI 和作者均为虚构，不能
当作真实文献使用。

### 尚未完成的“真实使用”证据

本题评分中「真实使用与科研收益」占 40 分，要求有材料说明插件产物已经用在自己
研究的具体一步。**本包没有附带作者真实课题的 `.bib`、投稿记录或合作者批注**，
因此不能声称这部分得分。当前能提供的是：

- 一个可复现的合成端到端案例（`examples/`）；
- 一个可安装的插件结构和 59 项自测；
- 一套可交给真实用户在本地运行的命令与权限边界。

正式提交前，应把作者真实论文的脱敏 `.bib`/`.tex` 作为样例跑一遍，保留运行前后
的 `hygiene_report.md`、`key_map.json`、投稿系统/编译日志，以及“原做法耗时 vs
插件运行 + 人工复核耗时”的记录。没有这些材料，不应把合成结果写成真实收益。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 常见做法是“读一遍 `.bib`，凭语义说哪些像重复、哪些键不好”，容易：

- 把预印本和正式版算成两篇，或把同标题不同研究误合并；
- 改了键却不改 `.tex`，或改了 `.tex` 却漏掉 `\citep`/`\citet` 的可选参数；
- 不检查 `\cite` 与库的对应关系；
- 把 `file`/`annote` 原样带进分享文件。

本插件把这些变成确定性检查：重复必须有 DOI 或标题+年份+作者精确匹配；改键必须
有 `key_map` 并同步 patch；引用解析按命令族逐条记录；私有字段默认移除。以上差异
在合成例上可复现，但在正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 插件：`plugin/manifest.json`、`plugin/entrypoint.py`、`plugin/bibhygiene.py`
- 宿主适配：`scripts/run.py`
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、
  `references/failure-modes.md`
- 示例：`examples/`（合成，明确标注）
- 版本：1.0.0；Python 3.10+，仅标准库；无网络、无凭据

### 已知限制

- 未在玻尔科学空间 2026.12 桌面客户端内安装验证；目标入口是本地任务 + stdio
  协议，客户端 DSH bundle 仍需按官方兼容清单二次封装并在另一台机器复测。
- 一次只处理一个 `.bib` 和一个 `.tex`；不解析 PDF、DOCX、Zotero SQLite。
- `@string` 宏不展开，`crossref` 不继承，`\cites{a}{b}` 多参数命令只读第一组。
- DOI 只做语法检查，不联网验证；语法正确但指向错误的 DOI 检测不到。
- 标题相似度 0.92 以上只报告不合并；精确标题+年份+作者的误合并风险仍需人工看
  `duplicates`。
- 无官方分数、无真实用户研究、无“已用于某篇论文”的声称。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/plugins/challenge-cc48cba0
