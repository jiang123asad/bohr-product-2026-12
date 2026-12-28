# 母版链路复查

inspect_layout.py 仅用 Python 3.10+ 标准库，支持常规 Transitional OOXML PPTX，离线运行。读可信输入。test.py 另用 python-pptx 1.0.2，在临时目录建立演示文件。生成环节还需合适字体及可用 Office 环境。

    python -B test.py
    python inspect_layout.py target-template.pptx presentation.pptx > links.json
    libreoffice -env:UserInstallation=file:///app/work/lo-layout --headless --convert-to pdf --outdir /app/output /app/output/presentation.pptx
    pdftoppm -png -r 130 /app/output/presentation.pdf /app/work/render

工具名称以实际环境为准，PDF 仅在运行环境生成。先核返回码和文件时间，避免沿用旧 PDF。反复运行请用新目录和唯一的 Office 用户配置目录。

示例测试从一个自定名称版式新建一页，预期 same_canvas 为 true，第一页 exact_template_parts 为 true，unmatched 为空。依 presentation 的真实页序解析，逐页追踪版式、母版、主题及二进制摘要。脚本遇到缺失关系会停止并报出位置。摘要改变可能只是 Office 重排 XML，需要按几何与属性复查。名称或指纹相同不保证用对版式、视觉一致、没有遮挡或文字可编辑。更新模板后重新登记母版和插槽定位。

python geometry.py presentation.pptx 报告越界、占位符相对当前布局的位置尺寸差和非旋转文本框相交，默认容差 1 pt，仅作初筛。需 python-pptx 1.0.2。python -B test_geometry.py 在临时目录创建真实 PPTX，先验完整布局，再构造偏移。报告空数组表示未检出这三类风险。组合对象、旋转、图像文字、实际行距和字体替换需人工核对。
