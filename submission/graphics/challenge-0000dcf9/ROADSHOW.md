# G03 ROADSHOW：60 秒看见版本链与保护回滚

## 一句话

本包对已有 SVG 做**本地、确定性的文本/属性拼接编辑**，并用父版本检查、保护子树哈希和目标外字节比较验收；它不是生图模型，不会虚构新材质、新形状、重绘能力或官方效果。

## 60 秒演示

在本目录执行：

```bash
python -B scripts/demo.py
```

默认将合成输入和真实结果写到 `demo_output/`；也可指定其他本包内演示目录：

```bash
python -B scripts/demo.py --out demo_output_run2
```

演示直接使用自带 `examples/figure_v0.svg` 与 `examples/case.json`，不访问网络、不调用外部生成服务、不使用随机绘图。屏幕会逐项打印：

1. **两轮编辑与版本链**：`v0 -> r1 -> r2`，每轮显示父版本、提交状态、哈希前缀及真实文件路径。
2. **保护检查**：`#bg`、`#axis` 在编辑前后的子树哈希；子树覆盖全部后代。
3. **真实前后对照**：`before.png`、`comparison.png`、`pixel_diff.png` 和 `comparison.json`；打印精确变化像素数与 bbox，差异图由本次 base/final 渲染产生。
4. **真实输出**：最终 SVG、由最终 SVG 渲染的 PNG、`diff.patch`、编辑记录、版本清单、结果与独立校验报告。
5. **耗时与能力边界**：通常数秒内完成；超过 60 秒返回失败，不以静态截图冒充运行结果。

成功的末行类似：

```text
ROADSHOW PASS: status=ok, elapsed=...s
```

路径以实际运行环境为准，演示脚本会检查每个文件确实存在并核对版本哈希，不展示虚构路径。

## 演示背后的安全不变量

- 每轮显式 `base_version` 必须存在且就是当前父版本；未知版本不会回退到“当前文件”。SVG、PNG、JPEG 共用这一检查。
- 目标是保护元素本身、保护元素的后代/祖先，或与保护区域相交时，整轮拒绝。
- 编辑后再次检查保护子树、编辑后区域及目标外内容；任何保护复验失败都删除候选文件，不推进 `current`，不提交危险版本。
- 独立 edit 失败可保留其他成功 edit，但只要必需编辑未完成、渲染失败或必需契约字段未映射，整体 `status` 就不会是 `ok`。
- `output_contract.diff` 显式映射到 `diff.patch`；对照字段映射到真实 `comparison.png`/`pixel_diff.png`/`comparison.json`，校验器按输入类型验收 SVG、PNG 或 JPEG并独立重算视觉差异。

## 能做什么 / 不能做什么

| 能力 | 边界 |
|---|---|
| SVG 指定 id 的文字、颜色、线宽等局部修改 | 需要未压缩、可解析的 UTF-8 SVG；不是任意语义重绘 |
| 安全几何、`d`/`points`/`transform` 与本地 IRI 编辑 | 白名单和值语法校验；事件/外部 URI/`replace_with` 仍拒绝 |
| 真实前后三联图和精确 RGBA 差异 | 同尺寸才生成 `pixel_diff.png`；尺寸不同不伪造像素计数 |
| 多轮版本链、失败回滚、保护子树验证 | 不覆盖已有版本 id；失败轮次不进入版本链 |
| PNG/JPEG 有界重着色 | 不是对象级编辑，不恢复被遮挡内容，不创造材质或形状 |
| PNG 全通道像素证明 | 直接比较 RGBA 四通道，不依赖 RGBA `getbbox()`，不强制 numpy |
| JPEG 编码差异报告 | JPEG 重编码可能改变目标外像素，单独报告；有保护区发生编码变化时回滚 |

## 完整验收

```bash
python -B scripts/selftest.py
python -B scripts/adversarial_test.py
python -B scripts/demo.py
python -B scripts/run.py --input examples/case.json --out roadshow_check
python -B scripts/validate.py --input examples/case.json --result roadshow_check/result.json --report roadshow_check/validation.json
```

这些均是合成回归，不是官方评分或生图质量证明。

对抗回归额外展示两类不易从普通演示发现的边界：① 同一元素同时改属性/文字、prefix namespace、空文本、既有复杂 inline CSS、CRLF 字节保真；② 非法 path/transform、保护 `#id` 与编辑后区域、顶层父版本、sanitize 后版本文件名碰撞、结构化契约，以及 1×1 到非正方形的 PNG/JPEG 真实格式。测试在临时目录生成并清理全部位图，不把测试产物塞进提交包。
