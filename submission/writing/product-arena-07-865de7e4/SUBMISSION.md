# SUBMISSION — LaTeX 写作与编译

## 好任务

本 Skill 面向科研学术写作中的**“LaTeX 稿件写作、模板适配、语法/结构修复与多遍收敛编译”**任务，重点解决四大核心痛点：**编译得通**（多遍 TeX + BibTeX/Biber 收敛及精确到文件与行号的错误诊断）、**改得对**（数学公式、三线表/跨栏表、交叉引用与模板必填项严格对齐原文事实）、**交得可用**（交付结构清晰、配套 `.bib`/`.cls`/`.sty`/插图齐全的可继续编辑 `.tex` 工程及真实编译 PDF/PNG 预览）、**复现得了**（完整记录引擎、宏包、构建轮次与源码 `changes.diff`）。

- **适用场景**：破损 `.tex` 工程查错修复、Markdown/纯文本底稿转标准 LaTeX 学术稿件、期刊/会议/学位论文模板迁移、中英文（含 `ctex`/`xeCJK`/`xelatex`）双语混排构建、公式/三线表/参考文献修复。
- **边界与不适用情况**：不杜撰实验数据、参考文献条目或缺失图片；当运行环境未安装 TeX 引擎时如实执行静态语法/宏包/标签交叉核验并标记 `not_attempted_no_engine`，绝不伪造已编译通过的结论。

## 好作品

Skill 采用**“静态语法与项目暂存 + CJK 感知多遍编译闭环 + 事实保真审计 + 独立校验”**架构：

1. **`SKILL.md`**：提供三步零覆盖（Zero-Clobber）闭环工作流（`--stage intake` 非破坏性工程暂存、支持文件拷贝与初编译诊断 -> 基于 `/app/work/briefing.md` 直接编辑 `/app/output/main.tex` 完成全部 LaTeX 写作/模板适配/公式与 `booktabs` 三线表构建/报错修复并生成 `enrichment.json` -> `--stage finalize` 原地多遍收敛重编译、PDF 预览渲染与 `validate.py` 独立核验）。
2. **`scripts/run.py`（核心 LaTeX 分析、修复与多遍构建引擎）**：
   - **静态结构分析与自动修复**：检查花括号配对、`\begin`/`\end` 环境栈、行内/行间数学定界符与 `\left`/`\right` 配对、表格外未转义 `&`、重复 `\label`、未定义 `\ref`/`\cite` 及插图路径，并按需补齐 `amsmath`、`amssymb`、`mathtools`、`booktabs`、`multirow`、`tabularx`、`siunitx`、`graphicx`、`hyperref`、`ctex` 等宏包。
   - **智能引擎选择与多遍收敛编译**：自动识别中文字符、`ctex`/`xeCJK`/`fontspec` 切换到 `xelatex`/`lualatex`（或 `latexmk -xelatex`）；在检测到 `.bcf` 或 `.aux` 引用请求时自动串联 `engine -> biber/bibtex -> engine -> engine` 多轮构建直至交叉引用与文献编号完全收敛；失败时从 `.log` 解析精确文件名、行号与错误上下文。
   - **完整工程交付与视觉预览**：递归复制关联 `.bib`、`.cls`、`.sty`、`.bst`、子 `.tex` 与图像目录；成功生成 `main.pdf` 后自动通过 `PyMuPDF` 或 `pdftoppm` 渲染 `preview/page-*.png` 供版面检查，并执行源材料数值与引用保真审计（`fidelity_audit`）及 `output_contract` 全字段映射。
3. **`scripts/validate.py` 与 `scripts/selftest.py`**：独立复查 `main.tex` 静态合法性、`%PDF-` 文件头与编译声明一致性、源码变更差异及输出契约完整性。

## 好效果

已在本地合成破损工程、Agent 改稿闭环工程及含 Markdown 表格的转译案例上完成端到端自测（`python -B scripts/selftest.py` -> `SELF-TEST PASS`，仅报告本地合成验证结果，不编造官方基准分数）：

- **合成破损 `.tex` 修复（`examples/mini.tex`）**：自动补齐缺失的 `\end{itemize}`、转义正文 `&`、注释重复 `\label{sec:intro}`、为 `\toprule` 补充 `\usepackage{booktabs}`，确定性重复运行字节完全一致。
- **Agent 写作/改稿与契约填充测试**：通过 `--tex` 与 `--enrich` 完成带公式、交叉引用与 `booktabs` 三线表的稿件构建及 `fact_source_mapping` 审计，自定义 `output_contract` 字段 100% 非空填充并通过 `validate.py` 校验。
- **Markdown 表格转译与异常退化**：自动将 Markdown 管道表格转换为标准 `booktabs` 三线表；缺失输入文件时优雅返回 `status: error`。

公开作品仓库目录链接见根目录 `GITHUB_URL.txt`：`https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/writing/product-arena-07-865de7e4`。
