# SUBMISSION — 科研 PDF 结构化解析

作品：`research-pdf-structure-parser` Skill（`product-arena-08-3027d350`，Bohr Product 2026-12，Reading 01）。

## 好任务

科研阅读的第一步不是“总结”，而是把 PDF 还原成可信、可定位的结构：哪一段在第几页、
哪张表属于哪条题注、公式编号是多少、参考文献从哪里开始。通用 Agent 常见的问题是
把双栏读成串行、把页眉页脚拼进正文、把表格行列压成一段文字，最后给出一段“看起来
像全文”的文本，却无法回到版面核对。

这个任务值得做，因为后续的翻译、问答、抽取、知识图谱都依赖同一份结构。只要段落
顺序或表格单元格错位，后面的每一步都会放大错误。一个合格的解析结果必须同时满足：
文字逐字来自 PDF；阅读顺序符合版面；每段、每表、每公式都有页码与区块锚点；读不出
的部分被明确标注而不是补齐。

## 好作品

### 怎么用

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input --task /input/task.md --out /app/output --work /app/work

python /skills/weekly-skill/scripts/validate.py \
  --input /input --result /app/output/result.json \
  --report /app/output/validation.json
```

`run.py` 一条命令完成全部解析并写出 baseline。它从 `case.json` 的多种字段形态
（`pdf`/`pdfs`/`documents`/`files`/`materials`…）定位 PDF，也接受直接传入单个
`case.json`。无 PDF 时解析 `/input` 下全部 PDF；扫描件无文字层且有提供文本时，才降级
使用提供文本并明确标注。

### 关键设计

- **后端降级讲实话**：PyMuPDF → pypdf → `pdftotext -layout` → 提供文本。不同后端在
  `backend` 中记录；无 bbox 的后端会封顶置信度，不冒充版面级解析。
- **阅读顺序**：先去页眉页脚（页高上下 8%/8.5% 且为页码或在 ≥30% 页面重复），再用
  “全宽块分词带 + 左边界聚类分栏”恢复双栏/多栏顺序；跨栏标题、摘要和宽图表作为
  分隔带，不参与栏内排序。
- **章节层级**：已知章节名、编号标题（`1`、`2.1`）、字号/加粗三类证据；编号深度决定
  层级，未知标题按字号分级。首页前 30% 的最大标题识别为论文标题，不当作章节。
- **段落与断词**：按行距和缩进切段，仅在“行末连字符 + 下一行小写”时合并断词；页眉
  页脚、页码、脚注、表格/图区正文均从正文流中剔除并单独保留。
- **图表与题注**：题注正则识别 Figure/Fig./Table/Scheme 等；图区来自栅格图块和矢量
  绘图聚类；题注与最近的、水平有重叠的图/表区域关联（220 pt 内），无法关联则
  `caption_of: null`，不猜。
- **表格**：优先 PyMuPDF `find_tables()`，要求 ≥2 行、≥2 列、≥4 个非空单元格；否则
  只给保守的 1 列线启发式并标 `structure_confidence: 0.3`。空单元格是 `""`，不补造。
- **公式**：按“居中 + 数学符号 + 编号”识别为结构元素，保留逐字文本、编号、页码、bbox。
  `latex` 保持 `null`——PDF 文本层丢失上下标与分式结构，凭文本反推 LaTeX 会改变数学
  对象，因此明确写“未重建”。
- **参考文献**：从 References/Bibliography/参考文献 标题进入，逐条保留原文、页码、
  bbox、印刷编号；DOI/年份只从条目字符中正则提取，缺失即 `null`。
- **置信度**：由文字层密度、bbox 覆盖率、结构覆盖、阅读顺序歧义、字符洁净度加权；
  分数 <0.55 置 `partial`。报告写明“不是词准确率”，并列出未测量的维度。
- **契约**：`output_contract` 原样保留；可识别键填充，未知键置 `null` 并列入
  `contract_compliance.unmapped`。
- **失败诚实**：空输入 `empty`；扫描件无文本 `partial` + `ocr_required`；加密/损坏
  `partial` 并记录后端错误；不使用 OCR 静默补字。

### 适用条件

适用于有文字层的科研 PDF，尤其是双栏论文的正文、图表题注、表格、公式编号与参考
文献抽取。不适用于扫描件 OCR、公式语义解释、图表科学结论或方法复现。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 运行时生成的 3 页双栏合成 PDF | `status: ok`；6 个 section、9 个正文段落、2 条题注、1 张 3×3 表、1 个公式、1 个矢量图、3 条参考文献 |
| 页锚点 | 9/9 段落有 page + bbox；题注、表格、公式均有 page + bbox |
| 页眉页脚 | 重复页眉与页码进入 `page_furniture`，未出现在正文段落 |
| 双栏顺序 | 左栏 Introduction 在右栏 Methods 之前；Results 在 Discussion 之前 |
| 表格结构 | `pymupdf_find_tables`，3 行 × 3 列，单元格文本与生成值一致 |
| 公式识别 | `E = m c^2 (1)`，编号 `1`，bbox 居中 |
| 题注关联 | `Figure 1 → figure-001`，`Table 1 → table-001` |
| 独立校验 `validate.py` | `ok: true`，0 errors，0 warnings |
| 重复运行 | 段落 id、页码、文本前缀完全一致（确定性） |
| 空白 PDF（无文字层、无提供文本） | `status: partial`，0 段落，明确 `ocr_required`，不补造 |
| 扫描 PDF + 提供文本 | 降级 `provided_text_fallback`，段落可读，置信度 ≤0.4，uncertainty 明示无页面几何 |
| 纯文本 mini case | 5 个 section、13 个段落块、2 条题注、2 条参考文献；`status: partial`（无 bbox） |
| `output_contract` | 原样保留，可识别键全部填充 |

这些是工程可复现结果，不是平台评分。正式对照应由平台按题面生成。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 容易把双栏 PDF 按 PDF 内容流顺序读成“左一句、右一句”，并把页眉、页码
拼进正文。本 Skill 用版面坐标显式分栏、把重复页眉页脚单独归档，并给每段记录 bbox，
使“读错顺序”可以被人工按页核对。差异在合成双栏例上可复现，但正式案例上的幅度未知，
需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 解析器：`scripts/run.py`（Python 3.10+；PyMuPDF 优先，pypdf/poppler 降级）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`（运行时生成 PDF，无二进制 fixture）
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/expected.md`（合成，明确标注）
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/product-arena-08-3027d350
