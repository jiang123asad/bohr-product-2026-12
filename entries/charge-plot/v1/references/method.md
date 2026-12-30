# 方法说明：S02 电池充放电/循环性能图

## 目标

从电池测试 CSV 与作图配置 JSON 生成可复核的充放电与循环性能图。优先保证：工步/阶段识别正确、单位与比容量换算正确、CE/保持率严格服从配置、缺失数据不伪造、图稿元素与 gid/轴范围/标注一致。

## 输入归一化

### 列映射

- 圈号：`Cycle ID`、`Cycle_Index`、`cycle number`、`Cycle`、`循环号` 等，归一化后精确匹配，再做保守子串匹配。
- 工步：`Step Type`、`工步状态`、`Step`、`Mode` 等。
- 容量：含 `capacity`/`容量`/`比容量` 的列；按列名中的 `charge`/`chg`/`充` 与 `discharge`/`dchg`/`放` 分为充电列、放电列或通用列。
- 电压：`Voltage`、`电压` 等；`mV` 表头自动乘 0.001。
- 电流：`Current`、`电流` 等；仅用于无工步时的符号判别。

### 工步判别

1. 配置显式 `charge_steps` / `discharge_steps` / `rest_steps`（精确匹配后子串）。
2. 默认 Rest 词：`rest`、`ocv`、`静置`、`搁置`、`pause`、`idle`。
3. 默认 Discharge 词：`discharge`、`dischg`、`dchg`、`放`、`放电`；必须先于 Charge 判断，因为 `discharge` 含 `charge`。
4. 默认 Charge 词：`charge`、`chg`、`充`、`充电`。
5. 工步缺失或为空时，用电流符号：`I=0` 为 Rest，`I<0` 为 Discharge，`I>0` 为 Charge（`current_sign` 可反转）。
6. 工步与电流都不可用且无对应列时，全部按 Discharge 处理并写入 `step_inferred` 异常。

### 容量与单位

- 单位来源：表头括号 `(mAh)`/`[Ah]`、斜杠 `/mAh`/`/mA.h`/`/mAh/g`，或配置 `capacity_unit`。
- 归一化后识别：`mAh`、`Ah`（×1000）、`uAh`（×0.001）、`mAh/g`（已是比容量）。
- 活性质量：`active_mass` + `active_mass_unit`（mg/g/kg/ug），或旧字段 `active_mass_mg`；统一转为 mg，再换算为 g。
- 比容量：`mAh g⁻¹ = 容量(mAh) / 质量(g)`。
- 若数据已是 `mAh/g`，不再除质量；若无质量且不是比容量单位，降级为 `mAh` 并写入 `uncertainty`。
- 负容量取绝对值并登记 `negative_capacity` 异常。

## 曲线拼接与每圈容量

对每个圈、每个半圈（charge / discharge）：

1. 保留 CSV 行序，按 `step_raw` 连续分段。
2. 计算每段容量范围；若后一段起点低于前一段累计终点（超过容差），判为“每工步归零”，加偏移量 `prev_end - seg_min`。
3. 所有点减去全局最小容量，使曲线从 0 比容量起；若该半圈呈递减（剩余容量），用 `max - x` 镜像为递增。
4. 按容量升序排序；电压缺失的点仍可参与容量指标，但不进入曲线与 gid。
5. 半圈容量 `Q = max(x)`；`charge`/`discharge` 分别计算。只有二者均非空且 >0 才标记 `complete=true`。

## 指标

- **容量类型**：`retention_of`（`charge`/`discharge`）或旧字段 `capacity_type`；决定面板 (b) 容量曲线与保持率使用的容量。默认 `discharge`。
- **库仑效率**：`coulombic_efficiency` 为 `discharge/charge` 或 `charge/discharge`；仅完整圈计算：
  - `discharge/charge`: `Q_dis / Q_ch × 100`
  - `charge/discharge`: `Q_ch / Q_dis × 100`
  - 记录 mean/min/max/n 与逐圈 series；半圈缺失时 CE=null，不画 `ce` 点。
- **容量保持率**：`Q(target)/Q(base)×100`，只对完整圈计算；基准圈来自 `retention_base_cycle`（数字或 `first`）。基准缺失/不完整时所有保持率为 null；目标圈缺失或不完整时该目标为 null。series 只含可计算点。
- **循环统计**：`cycles_present` 为实际出现的圈数；`missing_cycles` 是 `min..max` 缺口；`missing_half_cycles` 是不完整圈。
- **目标圈**：`targets` 来自 `target_cycles`（旧）或 `cycles`（挑战契约），每项含 `capacity`、`retention_percent`、`present`、`complete`。

## 图稿

- `matplotlib` Agg 后端；`svg.fonttype='none'` 保证 SVG 文本可编辑；Arial 优先，回退到 Liberation Sans/DejaVu Sans；普通文字 5–7 pt。
- 画布宽度：`width_cm × 10` mm（或旧 `figure_width_mm`）；宽 ≤100 mm 时高宽比 0.56，否则 0.44。双面板宽度比约 1.08:1。
- 面板 (a)：
  - 每个选中圈 `chg-<n>` 实线、`dchg-<n>` 虚线，颜色 `tab10`/`tab20`。
  - x 范围 0..`max×1.22`；右侧留标注区，圈号 `cyclabel-<n>` 纵向散布且引线 `cyclead-<n>` 位于数据区右侧，不压曲线。
  - y 上下各 10% 余量；x/y 均用 `MaxNLocator`。
- 面板 (b)：
  - 左轴容量 `capacity`（缺失圈用 NaN 断线），范围 `0..max×1.15`。
  - 右轴同时放 `ce`（实心空心圆）与 `retention`（空心三角），范围 `0..max(110, 数据最大值×1.10)`，20 间隔刻度或 `MaxNLocator`。
  - 图例含 Capacity、Coulombic efficiency、Capacity retention；末个可计算 target 处标注百分比。
- 所有目标元素设置 gid；SVG 写出后由 `verify_svg` 重新解析检查缺失/重复 gid、宽度与文本数量。

## 可复现性

- 不使用随机数；相同 CSV + JSON 产生相同指标、SVG 与哈希（时间戳除外）。
- 输出 `figure_info.json` 记录列映射、单位、配置回显、有效配置、轴范围与可见刻度、gid 校验、逐圈指标与异常类别。
- `anomalies.csv` / `issues.json` 记录异常；`output_contract_check.json` 记录契约逐字段映射；`result.json` 记录产物 sha256 与验证摘要。
