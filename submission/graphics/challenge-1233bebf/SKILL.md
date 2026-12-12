---
name: relationship-arrow-layout
description: "G02 关系箭头与自动布局修复：流程图/关系图存在箭头未落到节点边界、方向反转、箭头样式不一致、连线穿过节点或相互重叠。"
version: 1.0.0
license: MIT
tags:
  - scientific-figures
  - bohrium-product-2026-12
triggers:
  - 流程图/关系图存在箭头未落到节点边界、方向反转、箭头样式不一致、连线穿过节点或相互重叠。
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

# G02 关系箭头与自动布局修复

## 何时使用

流程图/关系图存在箭头未落到节点边界、方向反转、箭头样式不一致、连线穿过节点或相互重叠。

## 输入

`case.json` 中的 `relations`/`graph`/`nodes`/`edges`，或包含 `diagram.svg` 的图稿包。

调用方式（技能安装后）：

```bash
python3 /skills/weekly-skill/scripts/run.py --input /input/case.json --out /app/output
```



## 输出

`figure.svg`、`figure.png`、`change_list.json`、`relations_check.json`、`result.json`。

所有输出写入 `/app/output`。PNG 必须由最终 SVG 重新渲染，不能单独画一遍。

## 工作流

1. 读取 `/input/case.json`，解析 `output_contract` 并原样保留。
2. 定位输入文件；找不到时写 `status=empty`/`error`，不生成假图。
3. 图结构
4. 执行任务专用检查/修复（见下）。
5. 写 `result.json`：`case_id`、`challenge_id`、`skill_version=1.0.0`、`status`、`summary`、`output_contract`、`artifacts`（含 sha256）、`sources`、`uncertainty`、`missing`、`change_records`、`validation`。
6. 运行 `/skills/weekly-skill/scripts/validate.py --input /input/case.json --result /app/output/result.json --report /app/output/validation.json`；结构错误退出 1。

## 方法要点

### 图结构
- 从 JSON 读取节点（id、label、x/y、w/h、shape）和边（from、to、label、arrow、style）。
- 从 SVG 读取时，按 `id`、`data-node`、文本与矩形配对恢复节点；按 `marker-end`、`data-edge`、路径端点恢复边。
- 先建立拓扑签名：节点 id 集合 + 有向边集合；修复前后必须完全一致。

### 布局
- 有坐标时保留人工布局；缺坐标时按入度分层，纵向或横向排布，层间距与节点尺寸由画布决定。
- 节点矩形按文本长度估算最小宽高，避免文字溢出；不改变节点文字内容。

### 箭头修复
- 端点必须落在目标节点边界（矩形/椭圆按射线求交），容差默认 1.5 px。
- 方向由 `from → to` 决定；若箭头在源端或方向反了，重建路径。
- 每条边只保留一个箭头 marker；不同边的 marker 统一为同一 `marker-end` 定义。
- 连线与节点 bbox 相交时，改用正交路由（L/Z/外侧绕行）；非相邻边交叉时记录 `edge_crossing`，尽量换道。
- 标签置于路径中点并避让节点；只移动标签，不改文字。

### 变更记录
- `change_list.json` 逐条记录 `edge_id`、问题类型、before/after 坐标、采用的路由。
- `relations_check.json` 记录节点数、边数、拓扑哈希、箭头方向和端点误差。

## 修复规则

- 只改几何（路径、端点、marker、标签位置），不改节点文本、节点 id、边方向语义。
- 无法确定端点归属的边标记 `flagged`，不猜测连接。
- 箭头样式冲突时以多数样式为准，并在 change list 说明。
- 自动布局只在缺坐标时启用；有坐标的图不做全局重排。

## 失败处理

- 节点/边引用不存在的 id：该边 `flagged`，不创建假节点。
- SVG 缺少 marker 定义：创建标准箭头 marker，并记录新增。
- 图结构为空：`status=empty`。
- 拓扑哈希变化：`validate.py` 退出 1。

## 边界与限制

只支持矩形/椭圆/圆角矩形节点；曲线路由以正交折线为主；极密集图（>100 节点）只保证不穿过节点，不保证最少交叉。

## 依赖

Python 3.10+；标准库 ElementTree。PNG 渲染可选 PyMuPDF 等。

## 合成示例

`examples/diagram.svg` 含 3 节点 3 边，故意制造 endpoint_miss、reversed_arrow、wrong_endpoint、inconsistent_arrowhead；自测四类问题全部检出，拓扑保持 3/3，输出 8 条问题记录，`status=ok`。

示例文件在 `examples/`，只含文本 SVG/JSON/CSV；位图/TIFF 在自测运行时生成，不进入包。示例输入明确标注 `SYNTHETIC EXAMPLE — NOT A FORMAL CASE ANSWER`。

## 自测

```bash
python3 /skills/weekly-skill/scripts/selftest.py
python3 /skills/weekly-skill/scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
```

自测只验证合成样例，不代表官方评分。
