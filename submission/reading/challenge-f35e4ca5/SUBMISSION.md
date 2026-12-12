# SUBMISSION — 科研图表解析

作品：`scientific-figure-interpreter` Skill（`challenge-f35e4ca5`，Bohr Product 2026-12，Reading 02）。

## 好任务

科研图表是论文里信息密度最高、也最容易被“读成一段总结”的部分。通用 Agent 常把
坐标轴单位看错（mV 当 V、对数轴当线性轴）、把图例颜色对应错、把不同子图的结论
混在一起，更严重的是给出图上并不存在的数值。评审要的不是一段流畅描述，而是：
每个数能否指回图中位置；哪些是图中直接可见，哪些只是合理推断；读不出的刻度是否
被如实标注。

这个任务值得做，因为图表解析直接决定后续的数据复用与结论核对。一个可信的解析必须
同时做到：面板/坐标轴/图例/系列有像素级定位；统计量（n、p、mean±SD）逐字来自题注；
没有标定就不把像素换算成数据点；无法辨认的标签单独列出而不是猜。

## 好作品

### 怎么用

```bash
python /skills/weekly-skill/scripts/run.py \
  --input /input --task /input/task.md --out /app/output --work /app/work

python /skills/weekly-skill/scripts/validate.py \
  --input /input --result /app/output/result.json \
  --report /app/output/validation.json
```

需要补读刻度/图例文字时，Agent 查看 `figure-report.md` 与 `panels.csv` 中的 bbox，
把带定位的转录写入 `/app/work/figure_notes.json`，再运行一次 `run.py` 即自动合并。
没有定位的 note 会被拒绝并列入 `rejected_notes`。

### 关键设计

- **像素测量而非“看图说话”**：Pillow 解码，记录尺寸/DPI/背景色/ink 比例；分析副本
  最长边 1200 px，所有 bbox 换算回原图像素。
- **面板检测**：先找覆盖 ≥62% 内容高度、且中段横向墨迹宽度 ≤7 px 的“细长轴线”
  （拒绝柱状图的填充边缘），相邻轴线对相距 15–68% 内容宽度即定义一个面板；找不到
  轴线对时退回白色间隔切分。最多 6 个面板。
- **坐标框与系列**：在面板内找左/右/上/下长线构成 plot frame；按 HSV 饱和度与色相
  聚类彩色像素，合并抗锯齿色，输出每类的 RGB/hex、像素数、占比、bbox。灰色/黑色
  被排除，避免把文字和坐标轴当成曲线。
- **题注绑定与统计**：题注可来自 `case.json`、sidecar 文本、或 PDF 文本中的 Figure
  块；n、p、mean±SD、95% CI、显著性标记、检验名称、轴/单位/尺度描述都用正则绑定到
  字符 span，validator 重新核对 `caption[start:end] == fact.text`。
- **三层证据**：`visible`（像素结构）、`reported_in_caption`（题注原文统计）、
  `inferred`（Agent 标注或标定后的像素轨迹）。结果同时给三个桶和一个合并列表；没有
  locator 的 observation 直接校验失败。
- **不造数据点**：只有 case 明确给出 `plot_bbox` + `xlim`/`ylim` 时才做颜色轨迹
  数字化；逐像素列取中位 y，按线性/log 映射，最多 400 点，标注方法、标定来源与
  caveat。没有标定时 `data_extraction.status: not_extracted`、`points: []`。
- **图例诚实**：只报告图例的彩色区域；图例文字不 OCR，`entries: []`、
  `status: not_read`，不根据颜色猜条目名称。
- **表格原样**：CSV/TSV/JSON/PDF 表逐字保留，空单元格为 `""`；表头括号中的单位
  单独记录，不做换算。
- **失败诚实**：无图 `empty`；图损坏 `partial` + error；无题注 `partial` 且不补轴
  标签；标定越界 `invalid` 且不出点；无定位 note 拒绝并记录原因。

### 适用条件

适用于有原图（或可渲染 PDF 页）+ 题注/原表的图表解析：折线/散点/柱状/多面板示意
图均可测结构；显微、凝胶、光谱图可测尺寸与内容区，但面板/坐标框检测可能退化为
单面板并明确标注。不适用于 OCR 文字识别、图表科学机理推断、或没有标定却要求“精确
曲线数据”的场景。

## 好效果

**没有运行平台正式三案例，因此不报告任何官方分数或相对基础 Agent 的分数增益。**
平台会用自己的固定案例和白板生成对照；本提交不冒充该对照。

已实际完成的本地验证（合成数据，仅用于工程验证，不是正式案例答案）：

| 检查 | 实际结果 |
|---|---|
| 端到端自测 `scripts/selftest.py` | `SELF-TEST PASS` |
| 运行时生成的 1500×600 双面板 PNG | `status: ok`；2 个面板；3 个颜色系列（2 条曲线 + 1 根绿柱；灰色不计） |
| 面板定位 | 面板 1 bbox ≈ `[115,29,740,544]`，面板 2 ≈ `[853,29,1478,515]`（原图像素） |
| 坐标框 | 两个面板 `frame_confidence: 0.85`，frame 与生成坐标轴一致 |
| 题注统计 | 解析出 `n = 8`、`p = 0.04`、`Mann–Whitney`；字符 span 与题注原文逐字一致 |
| 未读标签 | 每个面板的 x/y 刻度区与 panel label 均列入 `unreadable`（无 OCR，如实标注） |
| 标定数字化 | 声明 `plot_bbox/xlim/ylim` 后，蓝色/红色系列各追踪 >20 点，点全部落在声明的 x/y 范围内 |
| 无标定分支 | `data_extraction.status: not_extracted`，`points: []`，reason 明确 |
| Agent notes | 带 bbox 的 2 条 note 被接受；无 locator 的 1 条被拒绝并记录原因 |
| 无题注分支 | `status: partial`，caption 缺失列入 `missing`，不补轴/单位 |
| 表格 | 1 张 2 行 × 4 列表，`Mean (mV)`/`SD (mV)` 单位写入 `units_in_header` |
| 独立校验 `validate.py` | `ok: true`，0 errors（仅有“tick labels unread”预期 warning） |
| 确定性 | 重复运行的面板/系列/统计计数一致 |

这些是工程可复现结果，不是平台评分。正式对照应由平台按题面生成。

### 与基础 Agent 的预期差异（待平台验证）

基础 Agent 通常能给出一段“趋势向上/处理组更低”的描述，但难以给出像素 bbox、无法
证明统计量来自题注、容易在没有标定时报出“约 4.2”之类的读数。本 Skill 把“可见、
题注、推断”分桶，并让每个统计量带字符 span，使评审可以逐条回到原图/原题注核对。
差异在合成双面板例上可复现，正式案例上的幅度未知，需平台白板对照确认。

## 文件与复现

- 入口：`SKILL.md`
- 引擎：`scripts/run.py`（Python 3.10+；Pillow；PDF 渲染用 PyMuPDF/Poppler）
- 校验：`scripts/validate.py`
- 自测：`scripts/selftest.py`（运行时生成 PNG/CSV，无二进制 fixture）
- 规则：`references/method.md`、`references/output-contract.md`、`references/failure-modes.md`
- 示例：`examples/mini_case.json`、`examples/build_fixture.py`、`examples/expected.md`
- 版本：1.0.0

不含账号、令牌、API Key；不依赖作者个人文件或手工步骤。

公开作品链接已写入 `GITHUB_URL.txt`：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/reading/challenge-f35e4ca5
