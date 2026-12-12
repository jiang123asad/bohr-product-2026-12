# 提交说明：S06 出版级导出与预检

## 好任务

需要把图导出为 SVG/PDF/TIFF/EPS/PNG，检查字体嵌入、DPI、色彩空间、SVG 合法性、PNG/SVG 一致性和元数据。

这个任务的价值不在“把图画出来”，而在于把**可验证的图稿生产流程**交付出来：输入、判定规则、修复边界、失败时的诚实降级，以及每个结论的证据。

## 好作品

- **确定性基线**：`scripts/run.py` 不依赖随机数；同样的输入产生同样的 SVG/JSON（时间戳除外）。
- **任务专用判定**：不是通用“美化”，而是按本任务的检查项逐元素判定、逐条记录 before/after。
- **不臆造**：缺数据、缺标定、缺字体、缺像素尺寸时只降级并写 `uncertainty`，不补点、不造数、不伪造比例尺。
- **可复核**：`result.json` 记录契约、源文件、产物 sha256、问题数、验证结果；关键证明（几何哈希/字节外相等/重算统计/真实格式读取）在产物中可查。
- **可移植**：核心入口用标准库；绘图/渲染依赖在 README 与下文逐项声明，缺失时明确降级并给出可读错误。

## 好效果

合成自测实际结果：

5 种格式；32 项检查 0 fail/0 warn；PDF/TIFF/EPS/SVG/PNG 全部通过；`SELF-TEST PASS`。

自测命令与结果：

```text
python3 scripts/selftest.py
SELF-TEST PASS
```

**未运行任何官方评分/评测**；以上数字仅来自本包 `examples/` 的合成样例，不能外推为官方分数。

## 依赖

Python 3.10+；matplotlib、Pillow、PyMuPDF。EPS 由 matplotlib PS 后端生成，不需要 Ghostscript 写文件。

## 已知限制

TIFF 以 RGB 8-bit 为主，不输出 CMYK/16-bit；EPS 字体为 Type3，某些期刊要求 Type1/TrueType 时需外部转换；PNG/SVG 对比会受文字抗锯齿影响，mean 阈值不等于像素级完全一致。
