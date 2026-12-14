# 方法说明：G03 局部修改与版本保真

## 目标

只需要改图中某一处文字/颜色/线宽，要求其他字节保持不变，并保留可追溯的版本链。

## 输入与归一化

`versions/` 下的多轮 SVG，或 `base_svg` + `edits`/`requests` 列表。

## 算法

### 版本解析
- 按输入 rounds 顺序建立 base → 每轮编辑的链，每轮显式父版本必须存在且等于 current。
- 每轮记录输入版本、输出版本、请求的 edit id、目标元素 selector、属性/文本、保护区域。
- 若请求引用的 base 版本不存在或不是当前父版本，整轮标记 `base_mismatch`，不把修改应用到错误版本；SVG/PNG/JPEG 共用检查，缺失文件也不能触发自动发现回退。首轮未重复声明 parent 时服从顶层 `base_version`，不拿目录最后一项冒充指定底图。
- 除原始版本 id 外，还检查 sanitize/case-normalize 后的快照路径；两个 id 落到同一路径时整轮拒绝，不能覆盖先前版本。

### 局部拼接
- 用 `attr_span`/`inner_span` 定位目标属性或文本在原始字节中的区间，只替换该区间；其余字节原样保留。直接解码原始 UTF-8 字节，避免文本 IO 把 CRLF/CR 静默归一化；未编辑 base 快照也保持源字节。
- presentation 属性写入真实 SVG 属性；仅当 inline `style` 已含该属性时同步对应 declaration，避免轻量渲染器忽略新增 style 而导致视觉未改。未涉及属性不主动优化或重排。
- 属性写入前按目标元素校验白名单和值：presentation、常见几何、`d`/`points`/`transform` 使用受限语法；`url(...)`/`href` 只允许本地 `#id`，事件、外部/活动 URI、CSS 分隔符拼接与非有限/畸形数值拒绝。这里不是全文档 sanitizer。
- 目标是 `protected` 元素本身、其后代/祖先，或位于 protected 区域时拒绝修改，记录冲突。
- 每轮对保护子树做哈希；输出前后必须相等。保护或目标外内容复验失败时删除候选，current 和版本链不前进。

### 证明
- `verify_outside_equal`：从 base 和 final 中删除所有被编辑的区间，比较剩余字节；必须完全相等。
- `diff.patch` 是 unified diff，供人工复核。
- `before.png` 是实际 base 的渲染/解码；`comparison.png` 并排展示 BEFORE/AFTER/DIFF。相同尺寸时逐像素比较 RGBA，并生成品红变化掩膜 `pixel_diff.png`；`comparison.json` 记录精确变化数、bbox、源哈希与渲染器。不同尺寸只交付对照并报告 `comparable=false`，不缩放制造虚假像素证明。
- 无法做字节级拼接时（纯栅格图）降级为有界重着色，直接扫描 RGBA 四通道证明目标外工作像素不变，不使用 RGBA `getbbox()`。JPEG 编码后差异另列；触及保护区则回滚。

## 实现参考（仅借鉴规则，不新增运行时依赖）

1. SVG-Edit `sanitize.js` 的元素/属性白名单和本地 IRI 检查：https://github.com/SVG-Edit/svgedit/blob/master/packages/svgcanvas/core/sanitize.js 。本包仅把思路收窄到“本次编辑值”，不复制其全文档清洗行为。
2. ODiff 的真实 diff 输出、变化像素计数和 layout 差异语义：https://github.com/dmtrKovalenko/odiff 。本包用现有渲染器与 Pillow 实现精确 RGBA 对照，不调用 ODiff。

## 不确定度

- 所有坐标/像素类结果都带像素量化或 bbox 估算误差；报告中逐项给出，不把估算写成精确值。
- 缺失数据、缺失标定、缺失字体、缺失像素尺寸都进入 `uncertainty`/`missing`，而不是被默认值掩盖。
- 统计类结果注明是“原始观测重算”还是“汇总表代数换算/近似”。

## 可复现性

- 不使用随机数；如绘图需要抖动（散点），固定随机种子并在报告中说明。
- 输出 SVG 中的文本保持可编辑；PNG 只从最终 SVG 渲染。
- `result.json` 记录 `skill_version`、源文件、产物 sha256 和验证摘要。
