# PDF 解析结果可核验

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载，脚本可在本目录单独调用。extract.py 先把 PDF 解析成页块 JSON，layout.py 与 anchors.py 再核对顺序与定位，流程为解析、核对、交付。每个 test_ 文件中含完整的合成输入与预期条件，可复制并改为自己的合法输入。extract.py 以 PDF 路径为参数，layout.py 与 anchors.py 以 UTF-8 JSON 文件为参数，结果输出到标准输出或指定文件。原始资料和正式数据不随包提供。更换来源或规则需保留版本并重新测试。

## extract.py

先解析：把一份 PDF 转成带页码、bbox、栏号、y 与 role 的页块 JSON，可直接交给 layout.py 与 anchors.py。

输入是一个 PDF 文件路径。读取后端按可用性依次尝试，均为可选依赖：PyMuPDF（import pymupdf 或 fitz，page.get_text("dict") 取文本块与 bbox，无文本块时退回 get_text("words")）→ pypdf（page.extract_text，无坐标）→ pdftotext -layout（子进程调用，无坐标）。三者都不可用或都打不开时以中文说明退出，并提示改用平台 pdf-text-tool 的文本或 pdf-render-tool 渲染的页面。

输出 JSON 顶层含 pdf、page_count、backend、pages、furniture、stats、warnings。pages 每项给 page（1 起）、width、height、blocks、images（图像区域 bbox，仅定位用，不含文字）。blocks 按阅读顺序排列，每项给 id（如 p3b2，页 3 阅读顺序第 2 块）、text、bbox（[x0, y0, x1, y1]，左上为原点，取两位小数；后端无坐标时为 null）、column（1 起的栏号，0 为通栏块或已标 header/footer 的版面块）、y（bbox 顶边；无 bbox 时为 10 递增的流序号，不是页面坐标）、role（body、header、footer；使用者复核后可改为 title、heading、abstract、table、equation、caption、footnote、reference 等）、repeated_pages（仅页眉页脚候选带，列出重复出现的页号）。stats 给 pages、blocks 与 chars（非空白字符数）；furniture 汇总页眉页脚候选的 role、key、texts、repeated_pages 与 block_ids；warnings 记录无文字块页、缺 bbox 页、旋转页、后端无坐标与图像区域等提示。

排序规则是纯函数 order_blocks(blocks, page_width)：块宽大于等于 0.7 倍页宽视为通栏块，通栏块截断分栏流；分栏带内按水平区间重叠聚类成栏（从左到右编号 1 起），栏内按 y 排序并写 column 与 y；无 bbox 的块排在带 bbox 的块之后；缺 id 或空白 id 的块按最终阅读顺序补成 p{page}b{下标}，重复 id 只保留首次、其余补新 id，空文本块被丢弃。页眉页脚检测是纯函数 detect_furniture(pages)：页面顶部、底部各 8% 区域内的短文本（空白归一后不超过 80 字符，连续数字视为同一占位）跨 2 页及以上重复时记为 header/footer 候选并写 repeated_pages；同一短文本跨页出现在顶部、底部 15% 带内几乎相同的相对位置也记候选；无 bbox 的文本流只把流首、流末块作候选。候选只标 role 与 repeated_pages，不删除，命中后仍要回原页复核。

    python -B extract.py input.pdf blocks.json
    python -B extract.py input.pdf
    python -B test_extract.py

省略 blocks.json 时把结果 JSON 打印到标准输出。限制：只做版面启发式，不识别章节层级、表格行列、公式结构、参考文献，也不做 OCR；pypdf 与 pdftotext 后端不提供 bbox，无法判分栏与通栏，y 只是流序号；扫描页、空文字层、加密 PDF、旋转页、乱码字体与图片型表格需按 warnings 改用平台 pdf-text-tool 或 ocr-tool 补证并回原页核对。输出是待复核初稿，role、section、表格、公式与文献要在逐页复核后再进入 anchors.py 的清单。

## layout.py

输入有两种，脚本只读 page 与 blocks，不读 PDF 字节：

1. extract.py 的页块 JSON：整份原样传入即可，脚本只取 pages[].blocks 的 id、text、column、y、role，忽略 pdf、page_count、backend、furniture、stats、warnings 等键；可选 y_tolerance 默认 0.5，可加在顶层。
2. 手写的 pages 数组 JSON：每页给 page 与按阅读顺序排列的 blocks，每块给 id（字符串）、text、column（1 起的栏号，0 为跨栏块）、y（向下增大）与 role（body、title、heading、abstract、table、equation、caption、footnote、reference、header、footer 等）。示例见 test_layout.py 与 test_extract.py。

输出 issues、stats、furniture_candidates、block_index。issues 每项含 code、page、block、detail，code 为 duplicate_id、page_order、column_back、y_back、span_order、furniture_candidate、furniture_in_body、sentence_break、duplicate_text、duplicate_overlap，或输入或块有误时的 invalid_block、page_invalid、invalid_input。furniture_candidates 给出跨多页在页首或页尾重复的文本组，按空白归一后把连续数字视为同一占位，并列出页号、首尾位置与块 id；命中页眉页脚候选的块不计入正文。block_index 用块 id 回查 page、order、column 与 y。stats 给页数、块数、正文块数、版面块数与各 code 计数。缺字段的块记 invalid_block 后继续，不中断其余页。

    python -B layout.py input.json
    python -B test_layout.py

只作启发式初筛，不修改输入。sentence_break 只查前块不以句末标点收尾且后块以小写字母开头的相邻正文块，跨页也算相邻，标题、公式、表格与版面块不参与；重复块只看相邻正文块，含相同文本、相互包含和首尾重叠三种提示。多栏与跨栏的合法排法随版式变化，任何命中都要回原页确认，未命中也不等于顺序正确。

## anchors.py

输入有两种，脚本不读 PDF 字节：

1. 六类清单 JSON：给 page_count 与 text、sections、tables、figures、equations、references 六类数组，另有 required 与 equation_refs。每个元素给 id、page、block（章节可用 section 或 locator 代替）、status（resolved 或 unresolved）；unresolved 项写 reason，内容可为空，resolved 项的内容不得为空字符串。text 项给 kind 与 text；tables 项给 header 与 rows；equations 项给 number 与 latex 或 text；figures 项给 label 与 caption。equation_refs 每条给 number、page、block。required 的元素写类别名，或 text:title 这类必需正文类型。
2. extract.py 的页块 JSON：含 pages 且没有六类数组时，把每个块当作 text 元素，id 与 block 取块 id，kind 取 role（缺省 body），status 为 resolved，text 取块文本，required 缺省为空。页块模式没有图表清单，不判悬空图引用；适合先查页范围、块 id 唯一、定位与空文本，再补人工清单。示例见 test_anchors.py 与 test_extract.py。

输出 issues、gaps、uncertain、coverage、stats。issues 每项含 code、category、id、detail。结构类 code 为 missing_id、duplicate_id、page_invalid、page_out_of_range、missing_locator、missing_status、invalid_status、empty_not_unresolved、header_missing、header_invalid、rows_missing、row_width；对应类 code 为 caption_mismatch、missing_figure_label、dangling_equation_ref、dangling_figure_ref、ref_missing_locator、ref_page_invalid、ref_page_out_of_range、invalid_ref；输入类 code 为 page_count_missing、required_missing、invalid_required、invalid_element、invalid_input。gaps 只记必需类别为空或必需正文类型缺失；uncertain 记正确标为 unresolved 的条目以及没有被正文引用的图与公式，二者不与 issues 混放。coverage 按 text、sections、tables、figures、equations、references 给 total、located、resolved、unresolved、located_rate、resolved_rate 与 required，其中 resolved 按 status 计数，located 要求 page 在范围内且定位非空，表格与图对应题目的图表类。stats 给页数、元素数以及 issues、gaps、uncertain 的数量。

    python -B anchors.py input.json
    python -B test_anchors.py

只检查给定清单的结构与一致性，不解析 PDF 本身。公式编号去掉 Eq. 前缀与括号后比对；图号取 Figure、Fig 与 图 后的数字或带前导字母的编号；正文引用只识别这些常见写法，编号格式不同或 Figures 1 and 2 这类合写需人工确认。合并单元格与跨页续表仍需人工核对。

## 通用说明

适用条件：手头有 PDF，或已有 PDF 的解析记录与结构化清单，想先解析再核查是否完整、可回查、可继续处理。限制：extract.py 只按版面启发式切块，不判断文字是否逐字正确，也不还原表格与公式结构；layout.py 与 anchors.py 不读 PDF 字节、不判断文字是否逐字正确，也不替代目视核对，启发式命中和未命中都不能单独作为结论。失败处理：extract.py 在文件不存在、后端不可用或 PDF 打不开时以中文说明退出，按提示改用平台 pdf-text-tool 的文本再交给 layout.py；JSON 不是 UTF-8 或参数缺失时其他脚本报错退出，先修正输入再跑；字段缺失的条目多在 issues 中列出而不中断，逐条处理后重跑。复现方式：在本目录用 python -X utf8 -B 运行 test_layout.py、test_anchors.py 与 test_extract.py，应分别输出 PASS layout、PASS anchors 与 PASS extract；正式运行存下输入 JSON 与标准输出，更换规则或阈值后重跑对应 test_ 并保留版本。
