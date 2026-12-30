# 失败模式：S05 曲线图片的数据恢复与可编辑重绘

| 失败/边界 | 检测方式 | 行为 |
|---|---|---|
| 绘图区未知 | meta 缺失 → 自动检测深色矩形框 | 用 `auto frame`；有刻度锚点/刻度线标定时可 `ok`，否则 `partial` 并记录 |
| 自动框选也失败 | 暗线覆盖不足 | 8% 边距 `image-bounds fallback`，`partial`，写入 `uncertainty` |
| 缺坐标范围 | 无 xlim/ylim、无像素刻度锚点、无可检测刻度线 | `status=error`，`missing` 指明轴，不猜范围 |
| 缺刻度像素锚点 | 仅有刻度值 | 尝试检测轴框刻度线像素（数量一致才接受）；失败则用最外刻度作范围并标注 `ticks_span` |
| 刻度锚点与范围不一致 | `tick_check.consistent=false` | 以 meta 范围为准并记录不一致与最大相对差 |
| 对数轴非正范围 | 范围含 ≤0 | 降级线性并写入 `uncertainty`（或缺失时报错） |
| 系列缺颜色 | meta 未给或部分缺失 | 按图内高饱和主色顺序/默认 tab10 赋值，并逐系列写入 `uncertainty` |
| 系列颜色相近/重叠 | 最小色距、45 RGB 内重叠像素比例 | 容差自适应收紧 + 最近颜色互斥分配；报告重叠比例 |
| 曲线断点 | 相邻有数据列间隔 > `max_gap_px` | 分段、不跨 gap 连线，写入 `unresolved`，`partial` |
| 图例色块在绘图区内 | 靠近图边、宽而薄的孤立连通块（线）或极小孤立柱块不贴基线（柱） | 忽略并记录 `uncertainty`，不计入数据；不干扰同 x 范围内的曲线中位数 |
| 竖棒重叠/堆叠 | 连通域 bbox | 只报可见顶部与合并宽度，不拆成假柱 |
| marker 重叠 | 连通域面积 > max(4×中位,30) | 仅给合并质心，放大不确定度，写入 `unresolved` |
| 黑色/中性色系列误抓坐标框 | 颜色饱和度低且暗 | 掩膜剔除坐标框 2px 边框 |
| 无可用像素/无系列 | 掩膜/聚类为空 | `status=empty`，不生成假图 |
| 图片不可读/依赖缺失 | 打开或 import 异常 | `status=error`，summary 写明原因 |
| matplotlib 缺失 | import 失败 | `status=error`，写明缺 matplotlib |
| SVG 渲染器缺失 | PyMuPDF/cairosvg/rsvg/inkscape 均失败 | 保留 figure.svg，`figure.png` 告警降级，不伪造 PNG |
| 校验失败 | `validate.py` 发现表头/反算/文字/颜色/位图等问题 | 退出码 1 并列出错误项 |

## 通用原则

1. **先检测，再处理**：检测不到的差异不进入修复/补点逻辑。
2. **只恢复可见数据**：不补被遮挡/越界的点，不拆分重叠 marker，不跨 gap 插值。
3. **修不了就标记**：`uncertainty` / `missing` / `unresolved` 必须出现在产物中，
   不能静默通过；`partial`/`error` 如实写入 result.json。
4. **不伪造**：不编造坐标范围、刻度、数据点、颜色或实验记录；恢复值标注为估读。
5. **不嵌位图**：figure.svg 只能是真实矢量；校验明确禁止 `<image>`/base64。
6. **结构错误退出 1**：`validate.py` 对缺失产物、哈希不符、契约被改、标定闭环
   不成立、SVG 含位图或不可编辑文字等问题返回非零。

## 本任务的已知边界

- 颜色分离假设系列颜色可区分；同色重叠、渐变/热图、3D/极坐标图、误差棒像素不在
  自动恢复范围内。
- 紧贴/堆叠竖棒可能合并为同一连通域；散点重叠只给合并质心。
- 低分辨率图像半像素量化误差较大；线宽/抗锯齿带来约半像素以上误差。
- 图例文字本身不被 OCR；图例名称来自 meta，不依据图内文字猜测系列名。

## 运行前自检建议

- 运行 `python3 scripts/selftest.py` 确认环境与全部分支正常（输出 `SELF-TEST PASS`）。
- 对新 meta，先用 `digitize.py <image> <meta.json> <out>` 试跑，检查
  `result.json.status`、`digitization_summary.calibration_source`、
  `digitization_report.json.calibration.tick_check` 与 `fit_metrics`；
  失败时按 SKILL.md 第 5 步补规范化 meta 副本后重跑 `validate.py`。
