---
name: local-edit-versioning
description: "G03 局部修改与版本保真：只需要改图中某一处文字/颜色/线宽，要求其他字节保持不变，并保留可追溯的版本链。"
version: 1.0.0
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

`versions/v*.svg`、`figure.svg`、`figure.png`、`diff.patch`、`version_manifest.json`、`changes.json`、`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 版本解析
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 版本解析
- 按 `version`/`round`/文件名数字排序，建立 base → 每轮编辑的链。
- 每轮记录输入版本、输出版本、请求的 edit id、目标元素 selector、属性/文本、保护区域。
- 若请求引用的 base 版本不存在，整轮标记 `base_mismatch`，不把修改应用到错误版本。

### 局部拼接
- 用 `attr_span`/`inner_span` 定位目标属性或文本在原始字节中的区间，只替换该区间；其余字节原样保留。
- presentation 属性写入 `style` 时用 `replace_style_in_tag`，保留未涉及属性及顺序。
- 目标位于 `protected` id/区域时拒绝修改，记录冲突。
- 每轮对保护子树做哈希；输出前后必须相等。

### 证明
- `verify_outside_equal`：从 base 和 final 中删除所有被编辑的区间，比较剩余字节；必须完全相等。
- `diff.patch` 是 unified diff，供人工复核。
- 无法做字节级拼接时（纯栅格图）降级为有界重着色，并用像素掩膜证明目标区域外像素不变。

## 修复规则

- 只应用请求中列出的 edit；不顺手重排、不优化、不统一风格。
- 一个 edit 失败不影响其他独立 edit；失败项保留 base 内容。
- 版本号只增不改；不覆盖历史版本。
- 保护区域优先级高于用户请求，冲突必须显式报告。

## 失败处理

- base 版本缺失：`status=partial`，该轮 `base_mismatch`。
- 目标 selector 不存在：该 edit `skipped`，其余继续。
- 输出字节外区域不等：`validate.py` 退出 1。
- 版本链断裂：`status=error`，不生成伪版本。

## 边界与限制

字节级拼接要求输入是未压缩的 UTF-8 SVG；实体/命名空间重写会破坏区间假设，此时改用 XML 级替换并明确降级。

## 依赖

Python 3.10+；标准库 ElementTree、difflib。栅格降级需要 Pillow。

## 合成示例

`examples/figure_v0.svg` 两轮编辑：第一轮改标题颜色，第二轮改线宽；自测断言保护子树哈希不变、编辑区间外字节相同、diff 头正确。另造 `v9` 坏 base，输出 `status=partial`、`base_mismatch`，且 `stroke-width: 2.0` 未被应用。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
