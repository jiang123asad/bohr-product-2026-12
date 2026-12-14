---
name: local-edit-versioning
description: "G03 局部修改与版本保真：只需要改图中某一处文字/颜色/线宽，要求其他字节保持不变，并保留可追溯的版本链。"
version: 1.1.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - 只需要改图中某一处文字/颜色/线宽，要求其他字节保持不变，并保留可追溯的版本链。
  - 科研图稿批量生产
  - 需要可复现的确定性基线 + 不确定度报告
inputs:
  - case.json
  - 图稿包/数据文件（见下文）
outputs:
  - figure.svg
  - figure.png
  - result.json
---

# G03 局部修改与版本保真

## 何时使用

只需要改图中某一处文字/颜色/线宽，要求其他字节保持不变，并保留可追溯的版本链。

## 输入

`versions/` 下的多轮 SVG，或 `base_svg` + `edits`/`requests` 列表。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```



## 输出

SVG 输入输出 `versions/*.svg`、`figure.svg`、渲染预览 `figure.png`、`diff.patch`、`version_manifest.json`、`changes.json`、`result.json`。所有成功处理到最终图的格式另输出真实 `before.png`、三联 `comparison.png` 和 `comparison.json`；前后尺寸一致时另输出原尺寸 `pixel_diff.png`。PNG/JPEG 分别输出真实格式的 `figure.png`/`figure.jpg`，不额外伪造 SVG。

所有输出写入 `/app/output`。SVG 的 PNG 必须由最终 SVG 重新渲染，不能单独画一遍。60 秒合成演示见 `ROADSHOW.md` 与 `scripts/demo.py`；本技能是本地确定性编辑，不是生图模型。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 版本解析
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.1.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 版本解析
- 按 `version`/`round`/文件名数字排序，建立 base → 每轮编辑的链。
- 每轮记录输入版本、输出版本、请求的 edit id、目标元素 selector、属性/文本、保护区域。
- 若请求引用的 base 版本不存在，整轮标记 `base_mismatch`，绝不回退到当前版本；若版本存在但不是当前父版本，同样拒绝。SVG 与 raster 共用该检查。

### 局部拼接
- 用 `attr_span`/`inner_span` 定位目标属性或文本在原始字节中的区间，只替换该区间；其余字节原样保留。
- presentation 属性直接写入真实 SVG 属性；若原 inline `style` 已声明该属性则同步更新，避免只改 JSON/style 记录而渲染器仍显示旧颜色。同步只替换目标 declaration，保留无关 CSS 的原始字符；未涉及属性保持原位。
- 属性编辑采用按元素收窄的白名单和值词法校验：支持颜色/透明度/线型/字体、常见几何、`d`/`points`/`transform` 与本地 `url(#id)`；拒绝事件属性、外部/活动 URI、CSS 拼接和 malformed 数值。该校验只针对本次写入值，不宣称清理整份不可信 SVG。
- 目标是 `protected` 元素本身、其后代/祖先，或位于 protected 区域时拒绝修改，记录冲突。
- 每轮对保护子树做哈希；输出前后必须相等。保护、目标外内容或编辑后区域复验失败时删除候选、保持 current/父版本不变，不提交危险版本。

### 证明
- `verify_outside_equal`：从 base 和 final 中删除所有被编辑的区间，比较剩余字节；必须完全相等。
- `diff.patch` 是 unified diff，供人工复核；`comparison.png` 则由实际 base/final 渲染或解码生成 BEFORE/AFTER/DIFF 三联图。
- 同尺寸时 `pixel_diff.png` 用品红标出精确 RGBA 变化，`comparison.json` 记录变化数、bbox、源图哈希与渲染器；独立校验器会重算。尺寸不同则明确 `comparable=false`，不缩放伪造像素 diff。
- 无法做字节级拼接时（纯栅格图）降级为有界重着色，并直接逐像素比较 RGBA 四通道，证明目标外工作像素不变；不得依赖 RGBA `getbbox()`，也不强制 numpy。
- PNG 保持无损；JPEG 重编码可能改变目标外解码像素，单独记录 encoded proof。若编码变化触及保护区，候选回滚。

## 修复规则

- 只应用请求中列出的 edit；不顺手重排、不优化、不统一风格。
- 一个 edit 失败不影响其他独立 edit；失败项保留 base 内容，但整体不能因此仍为 `status=ok`。
- 版本号只增不改；不覆盖历史版本。
- 保护区域优先级高于用户请求，冲突必须显式报告。

## 失败处理

- base 版本缺失：`status=partial`，该轮 `base_mismatch`。
- 目标 selector 不存在：该 edit `skipped`，其余可继续，但必需编辑未完成使整体 `status=partial`。
- 保护哈希/区域复验失败：候选事务回滚，不增加版本、不推进 current，整体 `status=partial`。
- 渲染/对照生成失败或 contract 必需字段 `unmapped`：整体不得为 `ok`；`diff` 显式映射 `diff.patch`，`before_after`/`pixel_diff`/`comparison_report` 分别映射真实对照产物，不误配到 `figure.png`。
- 输出字节外区域不等：`validate.py` 退出 1。
- 版本链断裂：`status=error`，不生成伪版本。

## 边界与限制

字节级拼接要求输入是未压缩的 UTF-8 SVG；不支持任意语义重绘、生成新材质或对象级栅格编辑。`replace_with`/外部素材替换仍拒绝；允许的 `href` 编辑仅为既有 `<use>` 的本地 `#id`。几何属性只接受白名单内的明确语法，不等于任意形状生成。无法满足局部 span 或保护证明时拒绝/降级并写明原因，不自动把 XML 全量序列化冒充字节保真。

## 依赖

Python 3.10+；标准库 ElementTree、difflib。栅格降级需要 Pillow。

## 合成示例

`examples/figure_v0.svg` 两轮编辑：第一轮改标题颜色/文字，第二轮改线宽；自测断言保护子树哈希不变、编辑区间外字节相同、diff 映射正确，并直接读取前后渲染像素证明填色真实生效。另造 `v9` 坏 base、保护组后代、强制保护哈希失败、失败 edit、渲染失败、契约 unmapped、raster 保护区/父版本和 JPEG 格式回归；覆盖危险属性/外部 IRI 拒绝、合法几何与 transform、对照计数篡改、视觉契约映射及尺寸变化无伪 diff。`adversarial_test.py` 另验证 namespace prefix、空文本、复杂既有 style、path/comma-wsp 合法性、CRLF 原字节、同元素混合 edit、顶层父版本、保护 `#id`/区域、版本文件名碰撞、结构化契约及多种尺寸 PNG/JPEG。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python -B /skills/weekly-skill/scripts/selftest.py
python -B /skills/weekly-skill/scripts/adversarial_test.py
python -B /skills/weekly-skill/scripts/demo.py
python -B /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
