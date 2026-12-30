# 失败模式：S03 荧光显微组图与比例尺

## 异常 / 不确定 / 缺失的区分

`result.json` 与 `figure_report.json` 始终维护三个独立字段：

- `issues`（异常/冲突/契约破坏）：检测到硬问题，必须修复或明确降级；
- `uncertainty`（假设/近似/降级选择）：数据或元数据不完整时采取的保守假设；
- `missing`（应提供但缺失的输入项）：例如像素尺寸、通道元数据、通道对应页、图像文件。

三者不混放；任何一类非空都会使 `status=partial`（致命错误为 `error`）。

## 契约入口（`make_figure.py`）失败模式

| 触发 | 检测方式 | 行为 / 代码 |
|---|---|---|
| 无 `figure.json` / 非法 JSON | 文件存在性与 `json.load` | `status=error`，退出 1，`figure_json_missing` / `figure_json_invalid` |
| `samples` 为空 | 结构检查 | `status=error`，退出 1，`samples_missing` |
| 图像文件缺失 | 路径解析 | 该样品占位，`image_file_missing` + `missing: sample[...].image_file`，`status=partial` |
| 图像不可读 / 无帧 | Pillow 打开与 `seek` | `image_unreadable` / `image_empty`，占位；全无可用图像则 `error` |
| 无通道元数据 | OME/JSON 均无 `Channels` | 按页生成 `Channel N`，`channel_metadata_missing` + `missing: channel_metadata` |
| OME-XML 无法解析 | XML 解析异常 | 尝试同名 JSON；`ome_xml_unparsed` 进入 `uncertainty` |
| JSON 无法解析且无 OME 通道 | JSON 解析异常 | `sidecar_json_unparsed` + `missing: channel_metadata` |
| 通道重复 | 规范化名称集合 | 重命名为 `Name (2)`，`duplicate_channel_name` |
| 某样品缺某通道 | 规范通道并集 | 黑色占位（不伪造像素），`channel_missing_in_sample` + `missing: sample[...].channel[...]` |
| 某通道无对应 TIFF 页 | 页映射 | `channel_page_missing`，占位 |
| TIFF 页多于通道元数据 | 页数 vs 通道数 | 忽略多余页，`extra_pages_ignored` |
| TIFF 页少于通道元数据 | 页数 vs 通道数 | 缺页通道占位，`missing_pages_for_channels` + `missing: channel_pages` |
| 像素尺寸缺失 | OME/JSON 均无 `PhysicalSizeX` | 不画比例尺，`pixel_size_missing` + `missing: pixel_size`，`figure_info.pixel_size_um=null` |
| 像素尺寸单位未知 | 单位归一化 | 记 `unknown_pixel_size_unit`，按 `µm` 假设并写 `pixel_size_unit_assumed_um` 到 `uncertainty` |
| 像素尺寸越界（<0.065 或 >0.5 µm） | 文档范围检查 | 保留原值，`pixel_size_out_of_range` |
| OME 与 JSON 像素尺寸冲突 | 换算后比较 | 以 OME-XML 为准，`pixel_size_conflict` |
| 发射波长缺失 | `EmissionWavelength` 检查 | 列顺序回退元数据顺序，波段回退灰白，`emission_wavelength_missing` + `merge_band_fallback_gray` |
| 同通道发射波长冲突 | 跨样品比较 | 保留首次出现的波长，`emission_wavelength_conflict` |
| 位深缺失 | `SignificantBits` 缺省 | 按契约默认 `16`，`bit_depth_source=default` |
| 像素值超过声明位深 | `max > 2^bit_depth - 1` | 不改像素，`pixel_values_exceed_bit_depth` |
| 同一样品通道页尺寸不一致 | 形状比较 | 不改像素；Merge 零填充到最大形状，`channel_size_mismatch` |
| 通道无像素 | 合并统计为空 | 范围退化 `0–1`，`channel_has_no_pixels` |
| 显示范围违反契约 | `verify_display_range` | `display_range_contract_violation` |
| 比例尺候选越界/换算失败 | 占比与换算检查 | `scalebar_contract_violation` / `scalebar_impossible` |
| 内部审计失败（gid/纵横比/间距/文字/映射） | SVG/PNG/PDF 复审 | `internal_audit_failed`，`status=partial`，不静默通过 |
| `width_cm` 缺失/非标准 | 配置检查 | 缺失按 17.1 cm 并写 `uncertainty`；非标准保留并记 `width_cm_nonstandard` |
| 输出契约键无法映射 | `contract_compliance` | 保持 `null` 并列入 `unmapped`；未解释的键使 `contract_selfcheck.all_resolved=false` |

## 旧通用入口（`scripts/run.py`）失败模式

| 失败 | 检测方式 | 行为 |
|---|---|---|
| 通道显示范围不一致 | 跨面板百分位/元数据 | 统一范围并记录冲突（`issues`） |
| LUT 非法 | 颜色解析 | 灰度回退（`issues` + `invalid_luts`） |
| 无像素尺寸 | `pixel_size_um` 检查 | 不画比例尺，`uncertainty` + `missing` 语义，`status=partial` |
| 通道数不匹配 | 页数 vs 元数据 | 缺通道不补，记 `issues` |
| 面板标签重复 | 标签集合 | 重新编号/标记 |
| 无图像 / 不可读 | 文件与 Pillow 异常 | `status=empty` / `error`，不生成假图 |

## 通用原则

1. **先检测，再修复**：检测不到的差异不进入修复逻辑。
2. **只修允许修的层**：显示范围、标题、布局、比例尺可以计算/重排；原始像素、实验测量值、受保护数据不得改。
3. **修不了就标记**：异常、缺失、不确定必须写入对应字段并在报告中可见，不能静默通过。
4. **不伪造**：不补数据点、不造比例尺、不编造像素、不把假设掩藏为事实。
5. **结构错误退出 1**：`validate.py` 对缺失产物、哈希不符、契约被改、关键不变量破坏返回非零。
6. **三列分离**：异常、不确定、缺失各自成列，便于定位与复核。

## 本任务的已知边界

只支持 2D 荧光图；Z-stack 投影、时间序列、去卷积、细胞计数/分割不在范围内；OME 只读取常用 `Pixels`/`Channel`/`TiffData` 属性；不重绘显微结构，不裁剪/翻转/旋转，不非等比拉伸。
