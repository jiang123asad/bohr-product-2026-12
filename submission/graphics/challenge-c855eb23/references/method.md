# 方法说明：S02 电池充放电/循环性能图

## 目标

需要从电池测试 CSV 生成电压-容量曲线与循环性能图，核对单位、循环数、保持率和库伦效率。

## 输入与归一化

测试记录 CSV/TSV + 绘图配置 JSON（活性物质质量、容量类型、误差/保持率基准、目标循环、选中循环）。

## 算法

### 表格解析
- 列名兼容中英文与单位后缀：`Cycle|循环`、`Step|工步|Mode`、`Capacity(mAh)|容量`、`Voltage(V)|电压`、`Current(mA)|电流`、`Coulombic Efficiency(%)|库伦效率`。
- 工步优先用 `Step` 文本判断 charge/discharge/rest；无工步时用电流符号（可配置 `current_sign`）；两者都没有则全部按 discharge 处理并声明。

### 单位与指标
- 容量单位从表头括号或 `capacity_unit` 读取：`mAh`、`Ah`、`µAh`、`mAh/g`。
- 若给 `active_mass_mg`，比容量 = 容量(mAh) / 质量(g)；未给质量且不是比容量单位时，只画 mAh，绝不假设质量。
- 每循环充电容量 = charge 段最大值；放电容量 = discharge 段最大值；按 `capacity_type` 选择。
- 保持率 = Q(target)/Q(base)×100；base 可为 `first` 或指定循环；目标循环缺失时返回 null，不插值。
- 库伦效率 = discharge/charge×100（可配置反向），记录均值/min/max/n。

### 图
- 面板 (a)：选中循环的电压-容量曲线，charge 实线、discharge 虚线，颜色按循环渐变，端点标循环号。
- 面板 (b)：容量-循环散点/线 + 右轴库伦效率；缺失循环用 `None` 断开，不用直线跨过。
- 轴标题、单位、图例、面板编号、保持率注释齐全；宽度由 `figure_width_mm` 控制。

### 记录
- `figure_info.json` 记录列映射、单位换算、活性质量、每循环统计、缺失循环、配置回显、渲染器/DPI。

## 不确定度

- 所有坐标/像素类结果都带像素量化或 bbox 估算误差；报告中逐项给出，不把估算写成精确值。
- 缺失数据、缺失标定、缺失字体、缺失像素尺寸都进入 `uncertainty`/`missing`，而不是被默认值掩盖。
- 统计类结果注明是“原始观测重算”还是“汇总表代数换算/近似”。

## 可复现性

- 不使用随机数；如绘图需要抖动（散点），固定随机种子并在报告中说明。
- 输出 SVG 中的文本保持可编辑；PNG 只从最终 SVG 渲染。
- `result.json` 记录 `skill_version`、源文件、产物 sha256 和验证摘要。
