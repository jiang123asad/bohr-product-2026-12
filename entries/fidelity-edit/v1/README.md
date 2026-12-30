# 科研写作｜保真改写：AI 特征如何改得更好（ai-e194e609）

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载（评测挂载点 `/skills/weekly-skill`），也可在本目录单独调用脚本。`examples/` 与 `scripts/selftest.py` 中的内容全部为合成演练数据，不代表任何正式案例或正式答案。更换规则需同步更新 `references/method.md`、`validate.py` 与自测。

只改编辑圈定的编号目标段（E01—E08，公开开发案例 E01—E09；或黄色高亮所在段）；未编号段落是只读上下文，逐字保持。输出逐段可直接替换的成稿、逐句改动对照、保真核对表、特征台账、diff 与统计。

## 安装与运行

```bash
python -B /skills/weekly-skill/scripts/run.py \
  --input /input/case.json --task /input/task.md \
  --out /app/output --work /app/work
python -B /skills/weekly-skill/scripts/validate.py \
  --input /input/case.json --result /app/output/result.json \
  --report /app/output/validation.json
python -B /skills/weekly-skill/scripts/selftest.py
```

`--input` 可给 `case.json` 或目录；`--task` 缺省 `/input/task.md`，不存在时忽略；`--out` 缺省 `/app/output`；`--work` 缺省 `/app/work`（读取可选的 `edits.json`，可被 `--edits` 覆盖）。脚本不联网、不写凭证、不读取 `/input` 与 `/app/work` 之外的内容。

## 文件与分工

- `SKILL.md`：入口与 frontmatter；流程、AI 特征维度清单、保真红线、专项检查。
- `scripts/core.py`：共享 IO 与数据结构：读取 case.json、txt/md/json、docx（zipfile + XML，无第三方依赖，提取段落、样式与高亮 run）、可选 pypdf；段落/句子切分、数字与引文抽取、output_contract 原样复制与字段自检、产物清单与 SHA-256。
- `scripts/features.py`：确定性 AI 特征检测器（9 类自动检测 + `FEATURE_DIMENSIONS` 14 维清单），返回带段落/句子/字符定位的 span。
- `scripts/fidelity.py`：纯函数保真检查（11 组受保护元素）、期望变化量计算、逐句对照、核对表行与 Markdown 渲染、前后统计；不写文件、不改文本。
- `scripts/run.py`：主入口：定位目标段 → 检测特征 → 最小改写基线 → 应用 `edits.json` 覆盖 → 保真检查与核对表 → 原位重建稿件 → 写全部产物与 `result.json`。
- `scripts/validate.py`：独立校验器：重读 case 与结果，检查字段、特征动作、核对表覆盖、逐行保真复检、锁定范围、contract 字段自检、全局数字/引文/引语一致、diff 与产物哈希。
- `scripts/selftest.py`：合成端到端测试：正常改写、作者覆盖、空输入、缺输入、锁定配置、纯函数保真失败样例。
- `references/method.md`：决策规则、阈值、红线与优先级。
- `references/output-contract.md`：`result.json` 字段、产物、状态语义与不变量。
- `references/failure-modes.md`：空、缺失、冲突、权限与降级行为。
- `examples/mini_case.json`、`examples/none.md`、`examples/expected.md`：六目标合成输入、无任务文件、预期输出说明。

## 输入

`case.json` 常见键：`case_id`、`manuscript` 或材料路径（`path`/`file`/`document` 等，docx 支持编号段与黄色高亮）、`targets`/`candidates`（每项 `id` 与 `text`/`quote`）、可选 `language`、`genre`、`tone`、`config`/`settings`/`options`（`locked_targets`/`locked_paragraphs`、`scope`、`author_requirements`）、`output_contract`。键名缺失时脚本不猜、不编造；Word docx 段落形如 `E01 ...` 时自动识别编号并把前缀原样保留在改后文本之外。

目标段定位优先级：显式 `targets`/`candidates` → Word 中 `E01` 等编号段落 → 含高亮 run 的段落（整段为可替换单元，高亮表达式记入 `highlight`）→ 检出特征的段落（未提供目标时，并在 `uncertainty` 说明）。

## run.py 输出（/app/output）

| 文件 | 内容 |
|---|---|
| `edited_manuscript.md` | 仅目标段被替换、其余段落逐字保持的成稿 |
| `before_manuscript.md` | 原文，用于对照与 diff |
| `replacements.md` | 逐段替换稿：目标号、状态、原文、改后、改动理由（可直接粘贴） |
| `fidelity_checklist.md/.csv` | 保真核对表：每目标 11 组检查结论、待复核项、状态 |
| `sentence_changes.md` | 逐句对照：目标、动作、原文、改后、改动理由 |
| `feature_ledger.csv/.json` | 每个特征 span：定位、引用、动作、替换、理由、meaning_risk、preserved |
| `ai_feature_checklist.json` | 14 个 AI 特征维度、本次命中数与改写后残留数 |
| `stats.json` | 全局与逐目标前后字数/词数/句数、相似度、特征数变化 |
| `edit_diff.patch` | 统一 diff |
| `fidelity_report.json` | 全局保真报告：数字/引文/引语/术语/否定/限定/强度/因果/条件/边界/研究状态、逐目标摘要 |
| `result.json` | 主结果：含上述字段与 `targets`、`replacements`、`fidelity_checklist`、`sentence_changes`、`unchanged_targets`、`declined_edits`、`scope_check`、`config_used`、`contract_selfcheck`、`artifacts`、`sources`、`evidence`、`uncertainty`、`missing`、`change_records` |

## 改写与覆盖

`run.py` 先写一版确定性基线（删除空连接词与空框架、中性化拔高、合并双层情态、把 not-X-but-Y 改为 Y rather than X、替换破折号、标注三连/无出处泛化）。更好的成稿由代理按 `SKILL.md` 写入 `/app/work/edits.json` 后重跑 `run.py` 生成：

```json
{"targets": {"E01": "整段替换文本"},
 "features": {"F0004": {"action": "keep", "note": "作者保留该三连"}}}
```

`targets` 覆盖优先于逐特征；`keep` 会从基线结果还原原 span；`flag` 保留为待作者裁定。覆盖后的文本同样要过保真核对表与 `validate.py`。

## 保真检查与状态

`fidelity.check_target` 把每段拆成 11 组受保护元素并比较改写前后的多重集：数字/单位、引文编号、引语原文、术语/缩写（丢失或新增=error）；否定（新增=error，减少超出台账解释=review）；限定语（新增或超量减少=review）；论断强度、因果（新增=error，减少=review）；条件、外推边界（丢失=error，新增=review）；研究状态（计划/示例标记丢失、计划被写成已完成=error，观测/解释标记变化=review）。台账中 `not_x_but_y` 与双层情态改写造成的否定/限定减少记为 `expected`（已解释），不算错误。

状态：`ok` 全部目标改后通过且无遗留项；`unchanged` 原样保留（原句已清楚）；`locked` 配置锁定；`flagged` 需作者裁定；`needs_review` 有复核项；`error` 保真失败。整份 `result.json` 的 `status` 在存在 flag、待复核或保真错误时为 `partial`，无输入为 `empty`，读不到输入为 `error`。

## 限制与失败处理

- 规则是词汇与 span 级的，反讽、领域修辞、跨段论证结构需代理人工判断（对应清单中 5 个非自动维度）。
- 不是查重、引文真伪核验或翻译工具；不编造引文、数据或未做的检查。
- 无法保证改写语义完全相同；不确定时保留原文并在核对表标 `needs_review` 或 `flagged`。
- 不处理法律/医疗安全声明、逐字引文段落与审稿回复信。
- docx 无高亮 XML 且无编号时回退到显式目标或含特征段落；缺目标段落记入 `missing`，其余照常处理。
- 输入不可读 → `status: error`；无稿件与目标 → `status: empty`；部分可处理 → `status: partial` 并列明不确定项。
- 包限制：最多 50 个 UTF-8 文本文件，单文件 ≤ 500 KB，总计 ≤ 2 MB，无符号链接；不放 pdf/docx/图片、凭证或正式案例答案。

## 复现

```bash
python -B scripts/run.py --input examples/mini_case.json --task examples/none.md --out /tmp/out --work /tmp/work
python -B scripts/validate.py --input examples/mini_case.json --result /tmp/out/result.json
python -B scripts/selftest.py
```

同一输入产生相同顺序的 id 与字节（无随机种子、无时间戳参与排序）。`selftest.py` 打印 `SELF-TEST PASS`，覆盖正常改写、作者 keep 覆盖、空输入、缺输入、锁定目标配置与保真失败样例。
