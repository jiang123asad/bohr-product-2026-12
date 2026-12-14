# 提交说明：G03 局部修改与版本保真

## 好任务

只需要改图中某一处文字/颜色/线宽，要求其他字节保持不变，并保留可追溯的版本链。

这个任务的价值不在“把图画出来”，而在于把**可验证的图稿生产流程**交付出来：输入、判定规则、修复边界、失败时的诚实降级，以及每个结论的证据。

## 好作品

- **确定性基线**：`scripts/run.py` 不依赖随机数；同样的输入产生同样的 SVG/JSON（时间戳除外）。
- **任务专用判定**：不是通用“美化”，而是按本任务的检查项逐元素判定、逐条记录 before/after。
- **不臆造**：缺数据、缺标定、缺字体、缺像素尺寸时只降级并写 `uncertainty`，不补点、不造数、不伪造比例尺。
- **可复核**：`result.json` 记录契约、源文件、产物 sha256、问题数、验证结果；关键证明（几何哈希/字节外相等/真实前后对照/精确 RGBA 差异/真实格式读取）在产物中可查，独立校验器会重算视觉差异。
- **安全确定性编辑**：白名单支持常见 presentation、几何、`d`/`points`/`transform` 和本地 IRI；拒绝事件、外部/活动 URI 与 CSS 拼接。presentation 写真实 SVG 属性并按需同步既有 inline 声明，避免渲染未生效。
- **可移植**：核心入口用标准库；绘图/渲染依赖在 README 与下文逐项声明，缺失时明确降级并给出可读错误。

## 好效果

合成自测实际结果：

2 轮正常编辑，`status=ok`；坏 base、保护组后代、保护复验失败、必需 edit 失败、渲染失败和契约必需字段 unmapped 均不得为 `ok`；保护失败候选不进入版本链。另覆盖 PNG 父版本/区域保护、RGBA 全通道像素比较及 JPEG 真实格式验收。合法几何/transform、危险属性和外部 IRI 拒绝、对照契约映射、对照计数篡改、尺寸变化无伪 diff 均有回归；并直接读取渲染中心像素确认填色确实由蓝变红，而非只检查 SVG 字符串。`SELF-TEST PASS`。

新增对抗回归实际覆盖 namespace prefix、空文本/零文本、含 data URI 与字符串分号的既有 style、path/arc/comma-wsp 合法性、CRLF base/final 原字节、同元素属性+文字混合 edit、顶层父版本选择、保护 `#id` 与编辑后区域回滚、版本 sanitize 文件名碰撞、结构化契约，以及多尺寸 PNG/JPEG；结果为 `ADVERSARIAL TEST PASS (94 checks)`。这些测试定位并修复的是可复现的保真/版本边界，不扩展 `replace_with` 或生图能力。

60 秒演示见 `ROADSHOW.md`：`scripts/demo.py` 打印 `v0 → r1 → r2`、保护哈希、真实 `comparison.png`/`pixel_diff.png`、变化像素数和本次输出路径，并明确本地确定性 SVG 编辑不是生图模型。

自测命令与结果：

```text
python -B scripts/selftest.py
SELF-TEST PASS
python -B scripts/adversarial_test.py
ADVERSARIAL TEST PASS (94 checks)
python -B scripts/demo.py --out /tmp/g03_demo
ROADSHOW PASS: status=ok
python -B scripts/validate.py --input /tmp/g03_demo/input/case.json --result /tmp/g03_demo/output/result.json --report /tmp/g03_demo/output/validation.json
{"ok": true, "errors": 0, "warnings": 0}
```

以上测试数字仅来自本包合成样例，不能外推为正式案例效果。平台公开满分快照为 **100**（attempt **159849**，2026-12-14 快照；作者排名 **1/32**），这是自动评分，不是作者自行运行的官方案例或人工获奖评审；本轮新增合成回归不代表新的官方分数。

## 依赖

Python 3.10+；标准库 ElementTree、difflib。SVG 渲染需要可用渲染器；栅格编辑、真实前后对照与验收需要 Pillow，不强制 numpy。

## 已知限制

字节级拼接要求输入是未压缩的 UTF-8 SVG；不会编造任意语义重绘或材质能力。白名单只校验本次写入值，不是全文档 sanitizer；`replace_with`、外部素材和对象级栅格替换仍不支持。前后尺寸不同只给真实并排对照，不给缩放后的伪像素 diff。栅格仅支持有界重着色。JPEG 重编码可能改变目标外解码像素，包内分别报告工作图像与编码后证明；若触及保护区则回滚，不声称 JPEG 可普遍做到目标外像素逐值不变。
