# 方法说明：S01 XRD 双面板图自检与修复

## 目标

XRD 图需要核对峰位标注、样品名、标准卡号、图例颜色、坐标刻度，并保持实验曲线不被重绘。

## 输入与归一化

图稿包中的 `data.json` + `figure.svg`，可选原始 `figure.png`；`data.json` 支持 `samples/series/curves/patterns` 等别名。

## 算法

### 数据归一化
- 样品字段兼容 `samples|series|curves|patterns|datasets`；名称 `name|sample|label`；颜色 `color|stroke|hex`；峰 `peaks|reflections|markers`；卡号 `card|pdf_card|standard_card`。
- 峰支持数值或 `{x, label, show}`；x 轴范围 `xlim|x_range`；刻度 `xticks`；轴标题 `xlabel/ylabel`；DPI `dpi|export_dpi`。

### 图解析
- 解析全部文本、曲线（polyline/path）和图例色块；用最大描边矩形 `find_plot_box` 找绘图区。
- 用 `xlim` 建立像素→2θ 的线性标定；峰标签按“数值接近”或“像素位置接近”匹配，匹配前排除刻度文本和标准卡号。
- 样品归属优先用文本填充色，其次用最近曲线；避免上下堆叠曲线把标签分错样品。

### 检查与修复
- 样品名：精确匹配；近似拼写（相似度≥0.8）改写；缺失时在绘图区左上补标签。
- 峰标注：数值错误改写数值；hkl 错误改写 hkl；位置偏差超过绘图区宽度 2% 时移动 x；缺失的峰在已有同组标注时补。
- 标准卡：`\d{2}-\d{3}-\d{4}`；错误卡号按样品顺序改写；缺失时补 `PDF#...`。
- 图例：颜色距离 >25 时改色块/曲线 stroke；标签错配时改写。
- 坐标刻度：按标定值反算，偏差超过范围 3% 时改写刻度文本；轴标题与 data.json 不一致时改写。
- 额外峰标注：无法在 data.json 找到对应峰的，保留原文并标 `flagged`，不删除。

### 曲线保持
- 对全部 path/polyline/line/circle 几何字段做哈希，修复前后必须一致。
- 曲线只允许改 `stroke` 颜色，不允许改 `d`/`points`。
- 若 data.json 提供 x/y 数组，可计算提取曲线与数据的相关系数；`r<0.95` 仅标记，不重绘。

## 不确定度

- 所有坐标/像素类结果都带像素量化或 bbox 估算误差；报告中逐项给出，不把估算写成精确值。
- 缺失数据、缺失标定、缺失字体、缺失像素尺寸都进入 `uncertainty`/`missing`，而不是被默认值掩盖。
- 统计类结果注明是“原始观测重算”还是“汇总表代数换算/近似”。

## 可复现性

- 不使用随机数；如绘图需要抖动（散点），固定随机种子并在报告中说明。
- 输出 SVG 中的文本保持可编辑；PNG 只从最终 SVG 渲染。
- `result.json` 记录 `skill_version`、源文件、产物 sha256 和验证摘要。
