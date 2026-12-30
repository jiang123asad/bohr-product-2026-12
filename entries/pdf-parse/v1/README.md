# PDF 解析结果可核验

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载，脚本可在本目录单独调用。每个 test_ 文件中含完整的合成输入与预期条件，可复制并改为自己的合法输入。命令行以 UTF-8 JSON 文件为参数，结果输出到标准输出。原始资料和正式数据不随包提供。更换来源或规则需保留版本并重新测试。

## layout.py

输入是 pages 数组，每页给 page 与按解析输出顺序排列的 blocks。每个块给 id（字符串）、text、column（1 起的栏号，0 为跨栏块）、y（向下增大）与 role（body、title、heading、abstract、table、equation、caption、footnote、reference、header、footer 等），可选 y_tolerance 默认 0.5。示例见 test_layout.py。

输出 issues、stats、furniture_candidates、block_index。issues 每项含 code、page、block、detail，code 为 duplicate_id、page_order、column_back、y_back、span_order、furniture_candidate、furniture_in_body、sentence_break、duplicate_text、duplicate_overlap，或输入或块有误时的 invalid_block、page_invalid、invalid_input。furniture_candidates 给出跨多页在页首或页尾重复的文本组，按空白归一后把连续数字视为同一占位，并列出页号、首尾位置与块 id；命中页眉页脚候选的块不计入正文。block_index 用块 id 回查 page、order、column 与 y。stats 给页数、块数、正文块数、版面块数与各 code 计数。缺字段的块记 invalid_block 后继续，不中断其余页。

    python -B layout.py input.json
    python -B test_layout.py

只作启发式初筛，不修改输入。sentence_break 只查前块不以句末标点收尾且后块以小写字母开头的相邻正文块，跨页也算相邻，标题、公式、表格与版面块不参与；重复块只看相邻正文块，含相同文本、相互包含和首尾重叠三种提示。多栏与跨栏的合法排法随版式变化，任何命中都要回原页确认，未命中也不等于顺序正确。

## anchors.py

输入给 page_count 与 text、sections、tables、figures、equations、references 六类数组，另有 required 与 equation_refs。每个元素给 id、page、block（章节可用 section 或 locator 代替）、status（resolved 或 unresolved）；unresolved 项写 reason，内容可为空，resolved 项的内容不得为空字符串。text 项给 kind 与 text；tables 项给 header 与 rows；equations 项给 number 与 latex 或 text；figures 项给 label 与 caption。equation_refs 每条给 number、page、block。required 的元素写类别名，或 text:title 这类必需正文类型。示例见 test_anchors.py。

输出 issues、gaps、uncertain、coverage、stats。issues 每项含 code、category、id、detail。结构类 code 为 missing_id、duplicate_id、page_invalid、page_out_of_range、missing_locator、missing_status、invalid_status、empty_not_unresolved、header_missing、header_invalid、rows_missing、row_width；对应类 code 为 caption_mismatch、missing_figure_label、dangling_equation_ref、dangling_figure_ref、ref_missing_locator、ref_page_invalid、ref_page_out_of_range、invalid_ref；输入类 code 为 page_count_missing、required_missing、invalid_required、invalid_element、invalid_input。gaps 只记必需类别为空或必需正文类型缺失；uncertain 记正确标为 unresolved 的条目以及没有被正文引用的图与公式，二者不与 issues 混放。coverage 按 text、sections、tables、figures、equations、references 给 total、located、resolved、unresolved、located_rate、resolved_rate 与 required，其中 resolved 按 status 计数，located 要求 page 在范围内且定位非空，表格与图对应题目的图表类。stats 给页数、元素数以及 issues、gaps、uncertain 的数量。

    python -B anchors.py input.json
    python -B test_anchors.py

只检查给定清单的结构与一致性，不解析 PDF 本身。公式编号去掉 Eq. 前缀与括号后比对；图号取 Figure、Fig 与 图 后的数字或带前导字母的编号；正文引用只识别这些常见写法，编号格式不同或 Figures 1 and 2 这类合写需人工确认。合并单元格与跨页续表仍需人工核对。

## 通用说明

适用条件：已有 PDF 的解析记录或结构化清单，想核查它是否完整、可回查、可继续处理。限制：两个脚本都不读 PDF 字节、不判断文字是否逐字正确，也不替代目视核对，启发式命中和未命中都不能单独作为结论。失败处理：JSON 不是 UTF-8 或参数缺失时脚本报错退出，先修正输入再跑；字段缺失的条目多在 issues 中列出而不中断，逐条处理后重跑。复现方式：在本目录用 python -X utf8 -B 运行 test_layout.py 与 test_anchors.py，应分别输出 PASS layout 与 PASS anchors；正式运行存下输入 JSON 与标准输出，更换规则或阈值后重跑对应 test_ 并保留版本。
