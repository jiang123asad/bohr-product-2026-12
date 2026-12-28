# 学术汇报逐页核对

Python 3.10+，依赖 python-pptx 1.0.2。使用已安装的 PowerPoint 解析环境，不联网。实际导出另需 Office 渲染器、可用字体和 PDF 栅格化工具。运行

    python -B test.py
    python story.py presentation.pptx plan.json
    libreoffice -env:UserInstallation=file:///app/work/lo-story --headless --convert-to pdf --outdir /app/output /app/output/presentation.pptx
    pdftoppm -png -r 130 /app/output/presentation.pdf /app/work/page

test.py 是可运行的最小合成示例，在临时目录生成两页并核对。plan 为计划 JSON 的结构，count 指精确页数，min_seconds 与 max_seconds 约束总时长。pages 按顺序给页码、角色、秒数、页上逐字主张 claim 和 sources。每一来源用 shape_id 绑定可读片段 visible，并提供 source、locator。先用 python-pptx 遍历 slide.shapes 读取实际编号，群组递归读取。示例无错时 issues 为空，出现问题时命令返回 2。每次重排页序或修改对象都重新核对。

只对原生文字、表格和常规图表系列做有限文本检查。引文、图片语义、X/Y 散点数据、版式遮挡、演讲节奏需独立复核。找不到依赖时按实际环境选择等效工具并如实记录。

python -B locked.py starting-deck.pptx presentation.pptx locks.json 比较编辑前后对象，python -B test_locked.py 展示用法。locks.json 为对象数组，例 [{"before":[1,2],"after":[2,3],"permitted":["bounds"]}] 允许首张幻灯片对象 2 移动或改变尺寸，映射到第二张对象 3。变化见 changes，超范围变化见 review。图像可核字节和裁切，文字框可核文本，表格和图表仅核可抽取的内容。无法确认整体视觉一致或自动发现漏登对象。只适用于有真实原稿的改稿任务。
