# SUBMISSION — 公式解析、符号落地与一致性核验

作品：`equation-structure-and-consistency` Skill（`challenge-7c37626c`，Bohr Product 2026-12）。

## 好任务

论文公式阅读的失败通常不是“LaTeX 不够漂亮”，而是：

- 上下标、分式、括号层级在转录时丢失，读者看到的公式与原文不是同一个对象；
- 变量表靠常识补全，没有指回原文的定义、单位与范围；
- 把“量纲对得上”说成“推导正确”，把一次代入说成“已验证”；
- 遇到没有公式表示、没有可复算数据的快照，凭 prose 反推公式或把未知填 0。

本任务值得做，因为公式是论文里最需要精确复用的对象。一个可复核的结果至少要保留
结构（MathML/LaTeX + 原始 MathML）、每个符号的原文定义与位置、每个检查的输入/输出/
容差，并且明确“这是一致性测试，不是证明”。

## 好作品

### 用法

```bash
python /skills/weekly-skill/scripts/run.py --input /input --task /input/task.md --out /app/output --work /app/work
python /skills/weekly-skill/scripts/validate.py --input /input --result /app/output/result.json
```

一次运行完成：公式提取 → LaTeX 转换 → 符号表 → 检查 → 结构化输出。

### 关键设计

- **MathML 优先**：读取 `artifacts/source-formulas.xml`（组织方提供的实际公式节点），
  保留 `disp-formula`/`math` 的 `id` 与 `<label>`；LaTeX 由 `mfrac/msup/msub/msqrt/
  mfenced/mtable` 递归转换，原始 MathML 一并保存，结构可对照。
- **PDF 只做保守重建**：只取含关系符的短行，Unicode 上下标/希腊字母/运算符映射为
  LaTeX；每条标记 `origin: pdf_text_reconstruction`、confidence 0.35、至少一条歧义
  说明。绝不把重建行说成权威转录。
- **符号落地**：每个符号匹配原文定义句式（`X is/denotes/...`、`where X is ...`），
  记录 definition quote、page、paragraph_id、char_span；单位只取定义中字面出现的
  `N`、`kg`、`m/s^2` 等；范围只取原文区间。找不到定义 → `origin: unknown`，不补
  常识单位。
- **四类检查**：量纲（单位→SI 指数向量，Add/Mul/Pow 传播）、数值代入（绝对/相对
  容差）、极限、符号恒等。每条检查记录 input/computed/expected/error。
- **绝不声称证明**：每个 check `proof: false`，顶层 `proof_claimed: false`；summary
  明说 SymPy 只做一致性测试。
- **缺失分支诚实**：无公式表示、无可复算数据 → `partial` +
  `insufficient_evidence: true`，列出缺失对象，不反推公式、不填 0。这对应组织方说明的
  第三个案例。
- **失败检查保留**：错误的 expected 值产生 `fail` 与 `partial`，不修改目标值来“通过”。

### 适用条件

适用于有 MathML/LaTeX/PDF 公式文本、需要结构化公式、变量表或数值/量纲复核的论文
阅读任务。不适用于公式图像 OCR、定理证明、完整推导生成，或没有公式表示的 prose
反推。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例与白板对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 合成 MathML | 3 个公式：`F=m·a`、`E=mc²`、`v=d/t` |
| LaTeX 结构 | `\frac{d}{t}` 保留分式；`{c}^{2}` 保留上标；`\cdot` 保留乘号 |
| 符号 | 8 个（F, m, a, E, c, v, d, t），均有原文定义/单位/位置 |
| 检查 | 2 个量纲 + 1 个数值 + 1 个极限，全部 pass |
| 故意错误 expected=11 | `bad-num: fail`，`status: partial`（未改目标值） |
| 证明声明 | `proof_claimed: false`，每个 check `proof: false` |
| PDF 分支 | 生成只含 `F = m a` 的 PDF，检出 1 条 `pdf_text_reconstruction` |
| 无公式分支 | `status: partial`，`insufficient_evidence: true`，不反推 |
| 独立校验 `validate.py` | `ok: true`，0 errors |
| `output_contract` | 原样保留，`equations/symbols/checks` 可识别键填充 |
| 示例 mini case | 1 公式、3 符号、3/3 检查 pass，`ok`，0 errors |

这些是工程可复现结果，不是平台评分。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 通常能抄出一段看起来像 LaTeX 的文本，但常见问题是：分式/上下标丢失、
变量表无出处、把量纲检查当证明、遇到没有公式的快照仍然“推”出一个公式。本 Skill
把结构保留、符号定位、检查输入输出和“不证明/不反推”变成可运行约束与校验。差异在
合成例上可复现；正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+；检查需 SymPy）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/mini_formulas.xml`、`examples/expected.md`
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/challenge-7c37626c
