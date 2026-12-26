# SUBMISSION — 科研图表解析

## 好任务

本 Skill 面向科研论文阅读与复核中的**“科研图表与全量原表结构化解析”**任务：围绕输入材料中实际给出的原图图像及全部原表，完成子图与绘图框像素标定、坐标轴类型（线性/对数）/刻度/单位识别、图例与颜色系列关联、图注统计量（`n`、`p`、`mean ± SD`、检验方法、比例尺）精确锚定、全量原表结构化提取，以及“图中直接可见（`visible`）/ 图注与原表报告（`reported_in_caption`）/ 标定或复核推断（`inferred`）”三层证据严格分离。

- **严格事实与缺口边界**：以实际输入文件与原论文为唯一事实依据，自动核验并更正与实际材料不符的领域或图型标签（`label_reconciliation`）；对正文中提及但未提供像素文件的其余图注显式登记为材料缺口（`unprovided_figures`），绝不构造像素测量或编造隐藏数据点。

## 好作品

Skill 采用**“像素几何与可选 OCR 测量 + 全页原表提取 + 图注锚定与缺口登记 + Agent 视觉转录守卫合并 + 独立校验”**架构：

1. **`SKILL.md`**：定义三步零覆盖（Zero-Clobber）工作流（`--stage intake` 非破坏性图像测量、子图裁剪、2x 放大与旋转 Y 轴 OCR、全页三线表与原表抽取及未供图缺口盘点 -> 阅读 `/app/work/briefing.md` 完成统一的 `enrichment.json` 子图轴/单位/图例/原表互证与契约填充 -> `--stage finalize` 守卫合并与 `validate.py` 独立校验）。
2. **`scripts/run.py` 与 `scripts/reading_common.py`**：
   - **图像子图、轴框、颜色系列与可选 Tesseract TSV OCR**：通过轴脊投影与白边分割自动识别多子图（`panels`）、绘图区边界、HSV 饱和色聚类系列与图例候选框；当运行环境存在 `tesseract` 时自动提取带像素框的刻度、轴标题、单位与子图编号，并根据正刻度序列比值自动判别 `log10` 与 `linear` 坐标轴。
   - **全量原表提取（零页数截断）**：扫描 `/input` 下全部 CSV/TSV/XLSX/JSON/Markdown 表格及所供 PDF 的**全部页码**（通过 `PyMuPDF` `find_tables`），保留表头单位与逐行原值。
   - **图号精确绑定、未供图缺口清单与标签纠偏**：按目标图号优先绑定对应图注，将其余未提供像素文件的 `Figure N` 列入 `unprovided_figures`；自动比对声明领域/图型标签与实测文本单位并输出 `label_reconciliation`；完整填充统一外层字段与 `output_contract` 全部键（零空值漏填）。
3. **`scripts/validate.py` 与 `scripts/selftest.py`**：独立核验像素框包含关系、图注字符偏移子串一致性、无定位符笔记拒收、未标定禁出数据点、表格行列规整性及契约完整性。

## 好效果

已在本地动态生成的双子图（含校准曲线追踪 + 柱状图）、多格式原表（CSV + Markdown）、未供像素图注缺口（Figure 2）及错误领域标签纠偏合成案例上完成端到端自测（`python -B scripts/selftest.py` -> `SELF-TEST PASS`，仅报告本地合成验证结果，不编造官方基准分数）：

- **读数、标定与原表覆盖**：准确识别双子图、颜色系列、图注统计量（`n = 12`、`p = 0.02`、`mean ± SD`）、2 张原表及像素到数据坐标的标定曲线追踪。
- **缺口诚实性与标签纠偏**：自动识别正文中未提供图像像素的 `Figure 2` 并记入 `unprovided_figures`；自动检测出错误声明的 `wrong_astronomy_label` 并按实际 `mV/Time` 材料予以纠偏；无定位符的推断条目被守卫准确拒收；所有 `output_contract` 字段均非空填充且通过 `validate.py` 零错误核验。

公开作品仓库目录链接见根目录 `GITHUB_URL.txt`：`https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/challenge-f35e4ca5`。
