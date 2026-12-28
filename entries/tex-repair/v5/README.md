# TeX Repair 1.0

离线工程校对。Python 3.10+，构建需指定已安装的 Tectonic 或 pdfLaTeX、XeLaTeX、LuaLaTeX。项目引用可能需要 BibTeX 或 Biber。PDF 页面检查可选 PyMuPDF。只在受控的隔离环境运行已检查的源码，不执行附带的 Makefile。预先准备宏包和字体，Tectonic 仅用缓存，可用环境变量 TEX_AUDIT_BUNDLE 指定已缓存的包位置。

在包目录复测，输出目录必须为源目录以外的新路径。

    python -B test_build.py
    python -B build.py example/main.tex run01 --engine tectonic
    python -B inspect_build.py run01/project/main.pdf pages01
    python -B inspect_build.py original edited audit01

前三条是本包演示。最后一条用于自己的两个源码目录，输入真实原稿 original 和修订稿 edited。示例预期一页，首行应解析 Table 1。示例是合成的速度计算。工程根目录为主文件所在目录，请预先分离旧同名 PDF。保留项目依赖和相对路径。

source.json 是源码指纹、文本数字和引用清单。build.json 记录调用及返回值，pass 文件为逐次回显，tex 日志可追溯加载环境。partial 需定位失败阶段。built_review 需看警告或未收敛原因。built 仅说明产生 PDF 且未命中已知告警。传统引擎最多五轮，首轮依据 bcf 或 aux 运行文献工具。Tectonic 用内置重跑策略。inspect_build 输出源码差异和前后清单，或输出逐页文本、边界提示以及前八页预览。

静态检查对单行字面键有效，动态生成、条件分支、跨行参数、外部引用、注释环境和未启用文件需结合最终日志复核。索引、术语表、复杂子工程和特殊字体须按模板另处理。文本框检查不能发现所有视觉问题。验收时分别记录构建成功、图文一致、数字保留、引用收敛、模板满足及重建成功，任何一项待确认都附具体位置。
