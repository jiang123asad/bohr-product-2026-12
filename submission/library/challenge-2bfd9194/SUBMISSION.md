# SUBMISSION — 科研资料入库、版本链与归档

作品：`research-file-ingestion-archiver`（challenge-2bfd9194，Bohr Product 2026-12，Library 赛道）。

## 好任务

科研资料交接时最危险的动作不是“整理”，而是“整理之后说不清动了什么”。一个课题文件夹里
同时存在草稿 v1/v2、v2 的副本、仪器原始导出、补充材料、中文实验记录和带 YAML 头信息的
论文稿；文件名相同不代表内容相同，内容相同也不代表可以删掉一份。基础 Agent 常见的做法
是给出一份分类建议，或者直接移动/覆盖文件，既不计算内容哈希，也不保留版本依据，出了错
无法回滚。

这个任务值得做，因为“可信入库”必须同时满足四件事：每个文件都能按字节校验；元数据每个
字段都知道出处；版本与重复按内容判断而不是按文件名判断；归档之后原始文件仍然原样存在。
Skill 把这四点固化为可复跑的流程和可独立核验的清单，而不是一段整理建议。

## 好作品

### 怎么用

1. `python /skills/weekly-skill/scripts/run.py --input /input/case.json --task /input/task.md --out /app/output`
   - 读取真实 `case.json` 与 `/input` 下的文件；逐文件计算 SHA-256，抽取元数据，
     重建版本链，识别重复，写冲突队列，复制并校验归档对象，生成 manifest、sidecar、
     restore plan 和可读清单。即使没有 Agent 判断，也会写出完整结果。
2. 阅读 `/app/output/inventory.md` 的冲突表；对需要裁决的条目写
   `/app/work/decisions.json`（`conflict_id` + `decision` + `note`），再运行
   `--stage finalize --decisions ...`。未裁决的冲突保持 `open`，不伪装成已解决。
3. `python /skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json`
   - 独立重算每个源文件与归档对象的哈希，检查覆盖、版本链、重复语义、计数和 contract。

### 关键设计

- **双重内容标识**：原始字节 SHA-256 用于归档与精确去重；文本规范化 SHA-256 用于识别
  仅换行/行尾空格不同的副本。两者都不使用文件名作为身份。
- **保守版本链**：文件名去掉 `vN`、`copy`、`final`、`draft`、日期等标记后成组，还要求
  文本相似度 ≥ 0.55、规范化文本哈希相同或扩展名相同；字节完全相同的副本被视为重复记录，
  不进入版本链。排序优先数字版本号，其次声明的 `modified_at`，最后路径；并列会报
  `version_branch`，不悄悄排序。
- **元数据出处**：优先级为 case 声明 > sidecar > 文档 front matter/标题 > 文件名 > null；
  每个字段记录 `{source, locator}`。声明哈希与内容不符时报 `critical` 冲突，绝不覆盖原值。
- **不可变归档**：`archive/<year>/<kind>/<slug>__<sha8><ext>`，复制后重新哈希，必须与源
  一致才写入 manifest；`SHA256SUMS` 可独立校验；`restore_plan.json` 给出恢复顺序、校验
  步骤和“只删除归档副本、不动原件”的回滚边界。
- **不动原件**：Skill 对 `/input` 只读；所有新增内容在 `/app/output`。二进制/不可解析文件
  仍然计算哈希并归档，同时标 `unreadable` 和 `partial`，不静默跳过。
- **契约保留**：`output_contract` 原样回显；可识别键填到顶层别名，未知键置 null 并列入
  `contract_compliance.unmapped`。

### 适用条件

适用于“有限文件快照 + 入库/版本/去重/归档/交接清单”的任务。不适用于实时云同步、删除或
重命名用户原件、科学内容正确性判断、保留期合规或法律授权判断。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成快照覆盖 | 7/7 文件入库；6 个唯一 SHA-256 |
| 版本链 | 1 条（`notes_v1 -> notes_v2`），latest 正确，相似度 0.8252 |
| 重复检测 | 1 组字节完全相同（`notes_v2` / `notes_v2_copy`），副本保留并链接 canonical |
| 冲突 | 2 条：声明哈希不符（critical）、输入 manifest 标记不可读（major）；均保持 open |
| 归档完整性 | 7 个对象逐字节复制，复制后 SHA-256 全部相等；`SHA256SUMS` 与对象一致 |
| 原件保护 | 运行前后 `/input` 全部文件字节相同，无移动/删除/改写 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| 重复运行 | 文件顺序、版本链、重复组完全一致 |
| 决策路径 | 对第一条冲突写入裁决后，状态变为 `resolved` 并留 change record |
| 空输入 | `status: empty`，空列表，不补造文件 |
| 缺失 case | `status: error`，退出码 2，写明路径 |
| Contract | 未知键 `reviewer_notes` 保留在 `output_contract`，置 null 并列入 `unmapped` |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 容易按文件名判断“同名即同版本”，或把内容相同的副本当成两篇资料；本 Skill 用
字节哈希与文本相似度分别处理精确重复和版本关系。基础 Agent 也常在报告里写“全部完成”，
而本 Skill 对不可解析的原始导出给出 `unreadable` 与 `partial`。以上差异在合成例上可复现，
正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+，仅标准库；PDF 可选 `pypdf`）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/fixtures/`、`examples/expected.md`（合成，明确标注）
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/library/challenge-2bfd9194
