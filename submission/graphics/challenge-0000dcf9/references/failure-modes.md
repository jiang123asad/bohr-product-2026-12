# 失败模式：G03 局部修改与版本保真

| 失败 | 检测方式 | 行为 |
|---|---|---|
| base 版本不存在/父版本不符/文件缺失 | SVG/raster 共用版本链解析 | 整轮 base_mismatch；禁止自动发现回退 |
| 目标 selector 不存在 | id/路径查找 | 该 edit skipped，整体不得为 ok |
| 保护元素后代或区域冲突 | protected 祖先链/子树/bbox | 整轮拒绝并记录 |
| 保护复验失败 | 候选子树哈希/编辑后区域/保护像素 | 删除候选并回滚，不提交版本 |
| 外部字节变化 | 删除编辑区间后比较 | 候选校验失败并回滚 |
| 事件属性、外部/活动 URI、CSS 拼接或 malformed 几何 | 编辑白名单与值词法校验 | 该 edit 失败；无其他成功 edit 时不提交版本 |
| 对照尺寸不同 | 实际 before/after 尺寸 | 保留真实三联图，`comparable=false`，不缩放伪造像素 diff |
| 对照计数/掩膜被篡改 | 独立 RGBA 重算与品红像素计数 | `validate.py` 退出 1 |
| path 无初始 moveto、负 arc 半径或 malformed comma-wsp | 完整 token/分隔符与参数检查 | 该 edit 失败，不提交 renderer 可能忽略的假成功 |
| 既有 inline CSS 含 URL/字符串分号 | declaration 级 lexer 与字符保留回归 | 只替换目标 declaration，不重建/截断无关 CSS |
| 版本 id sanitize 后路径碰撞或大小写碰撞 | 提交前检查本链已用规范化路径 | 整轮 `version_conflict`，保留首个快照与其哈希 |
| CRLF/CR 被文本 IO 归一化 | 直接解码原始 UTF-8 字节并比较 base 快照 | 未编辑换行不做 universal-newline 转换 |
| 栅格图无法拼接 | 输入类型检测 | 有界重着色 + RGBA 全通道像素证明 |
| 渲染/对照失败或契约必需字段 unmapped | 真实文件读取/contract compliance | 整体 status=partial/error，不得为 ok |

## 通用原则

1. **先检测，再修复**：检测不到的差异不进入修复逻辑。
2. **只修允许修的层**：文字/样式/布局可以改，原始测量值、实验曲线几何、受保护版本不得改。
3. **修不了就标记**：`flagged`/`missing`/`uncertainty` 必须出现在产物中，不能静默通过。
4. **不伪造**：不补数据点、不造比例尺、不编造 p 值、不把汇总值说成原始观测。
5. **结构错误退出 1**：`validate.py` 对缺失产物、哈希不符、契约被改、关键不变量破坏返回非零。

## 本任务的已知边界

字节级拼接要求输入是未压缩的 UTF-8 SVG；不自动以 XML 全量序列化冒充字节保真。栅格只做有界重着色，不生成对象、材质或形状；JPEG 重编码漂移单独报告，触及保护区即回滚。
