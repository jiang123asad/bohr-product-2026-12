# 方法说明：S04 样本量、误差棒与统计标注

## 目标

分组柱状图需要核对每组 n、误差棒类型（SD/SEM/CI95）、柱高、散点和显著性，且不能臆造原始数据。

## 输入与归一化

长表 `group,value[,subject]` 或汇总表 `group,mean[,sd,sem,ci,n]` + 配置（error_type、comparisons、y_label）。

## 算法

### 输入模式
- 有 `value` 列：原始观测模式；按组计算 n、mean、样本 SD（n−1）、SEM=SD/√n、CI95=t(0.975,n−1)×SEM。
- 只有 `mean`：汇总模式；可用 `sd`、`sem`、`ci_low/high`、`n`，缺 SEM 时由 SD/√n 推导，缺 SD 时由 SEM×√n 推导；不能从 mean 反推 n。
- 汇总列与原始观测同时存在时，逐组比较 declared n/mean/SD/SEM，偏差记 `declared_*_mismatch`，以原始观测为准。

### 图
- 柱高 = 组均值；误差棒按 `error_type`（SD/SEM/CI95）；原始模式叠加抖动散点（真实观测，不生成合成点）。
- 每组下方显示 `n=...`；n 缺失时不显示。
- 显著性：原始数据用 Welch t 检验；汇总模式仅在 mean/SEM/n 齐全时做近似并标注 `unverified`；p 缺失不画括号。
- 星号：`*** p<0.001`、`** p<0.01`、`* p<0.05`、`ns`。

### 报告
- `stats.json`：每组 n/mean/sd/sem/ci95/error_value/error_type/source、检验结果、声明列、行数/分隔符/编码。
- `issues.json`：样本量、均值、误差、显著性不可用等问题。

## 不确定度

- 所有坐标/像素类结果都带像素量化或 bbox 估算误差；报告中逐项给出，不把估算写成精确值。
- 缺失数据、缺失标定、缺失字体、缺失像素尺寸都进入 `uncertainty`/`missing`，而不是被默认值掩盖。
- 统计类结果注明是“原始观测重算”还是“汇总表代数换算/近似”。

## 可复现性

- 不使用随机数；如绘图需要抖动（散点），固定随机种子并在报告中说明。
- 输出 SVG 中的文本保持可编辑；PNG 只从最终 SVG 渲染。
- `result.json` 记录 `skill_version`、源文件、产物 sha256 和验证摘要。
