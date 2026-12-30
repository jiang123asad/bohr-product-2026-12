# 提交说明：G01 系列图版式与风格统一

## 好任务

同一论文或研究汇报的多张系列图，常见画布大小不一、字体字号混杂、线宽与配色不统一、面板编号格式不一致；新增或替换其中一张图时，又容易另起一套视觉规则。本 Skill 面向这类“已有系列图稿的统一与增量复用”任务：输入是一组 SVG 图稿、对象/素材说明、可选数据文件与样式要求（`case.json` 的 `style`/`style_spec`、`color_map`、`palette` 等），输出是风格统一后的可编辑 SVG、从最终 SVG 重渲染的 PNG、可复用的 `style.json`、逐元素 `style_report.json`、`issues.json` 和满足 `output_contract` 的 `result.json`。

不处理的情况：不根据文字描述从零编造图稿或科学内容，不补数据点、不拟合曲线、不改变实验数据、坐标范围、节点数量与遮挡关系，不替代人工判断图例的语义配色。这个任务值得做，是因为“统一”必须同时做到可执行、可核验、可复用：每一步样式修复都要有 before/after 与理由，数据几何要有前后哈希证明，新增图稿要能沿用已经确认的配置，而不是每次重新发挥。

## 好作品

- **入口与分工**：`SKILL.md` 给出输入输出、编号工作流、角色规则、契约自检、复用步骤和失败处理；`scripts/run.py` 是确定性主处理；`scripts/figurekit.py` 提供共享的 SVG/颜色/渲染/契约工具；`scripts/validate.py` 是独立校验器（结构错误退出 1）；`scripts/selftest.py` 跑端到端合成自测。`references/` 记录方法、输出契约与失败模式，`examples/` 是纯文本合成样例。
- **确定性基线**：不依赖随机数；同样的输入产生同样的 SVG/JSON（时间戳除外）。
- **任务专用判定**：文本按 `panel/title/axis/tick/annotation` 分角色套用字号；刻度标签必须整段是数值，`2θ (degree)` 这类以数字开头的轴标题仍判为 `axis` 并记录 `basis`。描边元素按 `axis/data/guide/other` 分角色设置线宽，图框与图内曲线不再被压成同一线宽。颜色按显式 `color_map` 或近色阈值合并，不猜语义。
- **逐项一致性检查**：跨图比较画布、字体族、每个文本角色的实测字号、每个线宽角色的实测线宽、面板编号格式与唯一性、颜色集合和坐标轴框；不一致项进入校验错误或 `anomalies`。`style_report.json` 逐图记录角色判定、变更明细与证据。
- **output_contract 字段自检**：`result.json` 原样保存契约；`figure_svg`/`figure_png` 填全部图的路径列表；`style_config`/`style_report` 填带 `path`、`sha256` 的对象（契约写明路径字符串时输出 `style.json`/`style_report.json`）；`issues` 填已修复问题；无法映射的键保持 `null` 并单独标为 `contract` 异常。`contract_compliance` 记录每个键的填写与类型检查结果。
- **异常单列**：已修复问题在 `issues.json` 的 `fixed`，角色回退、非角色线宽、调色板外颜色、缺失数据、未知契约键、渲染失败等在 `anomalies`，并带 `status=flagged|unresolved`；`uncertainty` 只写真实不确定处。
- **逐图证据**：每张图记录数据几何前后哈希、数据元素数、画布变化、角色字号/线宽实测值、PNG renderer/DPI；`result.json` 的 `evidence` 逐图引用源文件与产物 sha256。

## 好效果

以下结果来自本包 `examples/` 的合成样例与本地自测，不代表任何官方评分或正式案例结果。

正常合成样例（2 张 180×120 mm 图，2 份合成 CSV，共 2 张曲线图）实跑：

```text
python3 scripts/selftest.py
SELF-TEST PASS
```

同一流程手工复现：

```text
python3 scripts/run.py --input examples/case.json --out /tmp/out
{"status": "ok", "figures": 2, "changes": 27, "issues": 10, "anomalies": 0, "contract_ok": true, "validation_ok": true}
python3 scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
{"ok": true, "errors": 0, "warnings": 0}
```

实际验证内容：2 张 PNG 均由最终 SVG 重渲染；曲线采样点逐点未变且数据几何哈希前后相等；画布统一为 180×120 mm；字体族统一为 Arial；文本角色实测字号为 panel 11 / title 10 / axis 9 / tick 7.5 pt；线宽角色实测为 axis 0.8 / data 1.0 pt；面板编号为 A、B；`issues` 10 组、`anomalies` 0 条；`contract_compliance.ok=true`；`validate.py` 通过 103 项检查、0 错误、0 警告。

边界自测（同一 `selftest.py` 内）：把 `style_config` 契约改为路径字符串、加入未知契约键 `extra_field`、移除声明的数据文件后重跑。结果为 `style_config="style.json"`、`extra_field=null` 并列入 `contract_compliance.unmapped` 与 `anomalies`，缺失数据进入 `missing` 与 `anomalies`，`validate.py` 仍退出 0（只告警）。

仍会失败或有限制的情况：CSS 只覆盖常用子集；不下载外部字体，字体族只写入声明的字体栈；文本 bbox 是估算值，不用于数据判定；图例文字只在样式给出 `legend` 字号且图框内文本同列对齐时归为 `legend`，不识别图例色块与条目对应关系；没有坐标轴框的图无法验证 axis/tick 角色，会在 `anomalies` 标记；PNG 渲染器全部缺失时只交付 SVG 并标 `partial`。

## 依赖

Python 3.10+；标准库 `xml.etree.ElementTree`。PNG 渲染可选 PyMuPDF/cairosvg/rsvg-convert/Inkscape，缺失时降级为仅 SVG。

## 已知限制

CSS 选择器只覆盖常用子集（标签、类、id、内联、简单后代）；外部字体不做下载；文本 bbox 为估算值，不用于数据判定。
