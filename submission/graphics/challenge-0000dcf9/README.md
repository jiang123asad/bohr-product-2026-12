# G03 局部修改与版本保真

只需要改图中某一处文字/颜色/线宽，要求其他字节保持不变，并保留可追溯的版本链。

## 目录

```text
.
├── SKILL.md
├── SUBMISSION.md
├── GITHUB_URL.txt
├── README.md
├── ROADSHOW.md          # 60 秒两轮演示与能力边界
├── references/
│   ├── method.md
│   ├── output-contract.md
│   └── failure-modes.md
├── scripts/
│   ├── figurekit.py       # 共享 SVG/渲染/结果契约工具
│   ├── run.py             # 主处理
│   ├── validate.py        # 独立校验（按 SVG/PNG/JPEG 验收）
│   ├── selftest.py        # 合成端到端与失败回滚回归
│   ├── adversarial_test.py # 命名空间/CRLF/语法/版本路径等对抗回归
│   └── demo.py            # 60 秒真实输出演示
└── examples/              # 合成输入（文本文件）
```

## 快速开始

```bash
python -B scripts/run.py --input examples/case.json --out /tmp/out
python -B scripts/validate.py --input examples/case.json --result /tmp/out/result.json --report /tmp/out/validation.json
python -B scripts/selftest.py
python -B scripts/adversarial_test.py
python -B scripts/demo.py
```

演示与完整讲解见 [`ROADSHOW.md`](ROADSHOW.md)。演示默认写入新的系统临时目录，可用 `--out` 指定持久目录，避免把 PNG 运行时产物混入提交包。这是本地确定性 SVG 编辑，不是生图模型。


## 输出

SVG 输入输出 `versions/*.svg`、`figure.svg`、`figure.png`、`diff.patch`、`version_manifest.json`、`changes.json`、`result.json`。PNG 输入输出 `figure.png`，JPEG 输入输出 `figure.jpg`；校验器不会为栅格输入索要 `figure.svg`。栅格版本保持对应真实格式，JPEG 重编码漂移单独报告。

最终图可用时另交付 `before.png`、`comparison.png`、`comparison.json`；同尺寸前后图另有 `pixel_diff.png`。三联图来自实际 base/final 渲染或解码，差异图以品红标出精确 RGBA 变化，JSON 记录源哈希、尺寸、变化数和 bbox。校验器独立重算这些指标；尺寸不同时明确不生成像素 diff，而非缩放后伪造一致。

属性编辑采用元素/属性白名单和值校验，支持常见 presentation、几何、`d`、`points`、`transform` 与本地 `#id` 引用；拒绝事件属性、外部/活动 URI、CSS 拼接、缺初始 moveto 的 path 和 malformed comma-wsp。presentation 修改写真实 SVG 属性，并按需同步既有 inline 声明；同步时保留无关 CSS 声明的原始字符。UTF-8 SVG 的 CRLF 与未编辑 base 快照也按原字节保留。`replace_with` 和外部素材替换仍不支持。

保护校验失败不提交候选版本；必需编辑失败、渲染/对照生成失败或必需契约字段未映射时整体状态为 `partial`/`error`，不会标成 `ok`。

## 依赖

Python 3.10+；标准库 ElementTree、difflib。SVG 预览渲染优先使用 PyMuPDF/cairosvg 等已安装渲染器；栅格编辑、前后对照与独立像素验收需要 Pillow，不强制 numpy，也不调用 ODiff/SVGO/SVG-Edit/Inkscape 作为新依赖。

## 说明

- 公开作品链接：https://github.com/jiang123asad/bohr-product-2026-12/tree/main/submission/graphics/challenge-0000dcf9
- 合成示例只用于自测，不是官方 case 的答案；不要据此声称官方分数。
- 本包不包含 PNG/PDF/TIFF 等二进制样例；预览在运行/自测时从 SVG 生成。
