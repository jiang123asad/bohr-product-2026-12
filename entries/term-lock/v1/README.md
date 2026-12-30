# 术语锁定与双语段落核验

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载，脚本可在本目录单独调用。每个 test_ 文件中含完整的合成输入与预期条件，可复制并改为自己的合法输入。命令行以 UTF-8 JSON 文件为参数，结果输出到标准输出。原始资料和正式数据不随包提供。更换来源或规则需保留版本并重新测试。

## term_lock.py

输入 JSON 为 {"glossary": {"英文术语": "中文译名"}, "segments": [{"id": "P1", "section": "body", "src": "原文", "tgt": "译文"}]}。glossary 的键按英文词边界、大小写不敏感匹配，兼容常见复数（s/es/ies）；译名按中文子串匹配，应不少于两字且避免互为子串。可选顶层 variants 为 {"术语": ["备选译名"]}，glossary 的值也可写成 {"zh": "译名", "variants": ["备选译名"]}，备选译名用于识别被替换的译法。section 记 title、abstract、body、caption、conclusion 等分区，缺省为 unknown。

输出 violations 每条含 kind、id、section、term、expected、found：missing_expected 为 src 含术语而 tgt 缺锁定译名，found 列出命中的备选译名或其他术语译名；mixed_render 为同段出现锁定译名与备选译名；unexpected_render 为 src 无该术语而 tgt 出现锁定译名，仅作提示（level=hint）。conflicts 列出多译名冲突的词条、各译名对应的段号与 section；term_renderings 汇总每个术语的渲染与 conflict 标志；coverage 给出术语总数、已用与未覆盖术语、逐术语命中段数、违规段号和分类计数。input_issues 记录缺 id、重复 id、空译名等输入问题。

    python -B term_lock.py input.json
    python -B test_term_lock.py

适用于已有原文与逐段译文的场景，术语表须人工核准后再运行。脚本只核对给定术语表，不能发现未列入 variants 的新译法，也不判断译文语义正确性；中文短译名可能因互为子串产生误报。JSON 无法解析或 glossary/segments 类型不符时以非零退出，先核对输入版本与结构再重跑；单段缺 id 会按 S1、S2 顺延并记入 input_issues。

## parity.py

输入接受 {"source": [{"id": "P1", "text": "原文"}], "target": [{"id": "P1", "text": "译文"}]}，或 {"segments": [{"id": "P1", "section": "body", "src": "原文", "tgt": "译文"}]}；列表项可为纯文本并按 1 顺延编号，也可用 {"1": "文本"} 映射。id 按字符串比较与输出。可选 length_ratio_bounds: [low, high] 覆盖默认长度比阈值。

输出 issues 为确定不一致：missing_target 源有译无、extra_target 译有源无、duplicate_id、order_mismatch、empty_target、missing_number、added_number、missing_marker。review 为需人工确认：identical_to_source 与原文逐字相同、unit_check 数字保留但单位符号与中文别名均未检出、negation_check 源文含否定或限定表达而译文未见对应提示词、length_ratio 段落长度比越界。counts 给出源译段数、对齐数、各类计数；alignment 给出缺段、多段、重复与顺序结论。数字比较先去括注引用、统一全角与千分位并忽略尾零；图表公式标记规范为 fig、tab、eq、sec、cit、paren，图/表/式与 Fig./Table/Eq. 等价，源有译无才报 missing_marker。否定限定词只在源文命中且译文无「不、无、未、仅、至少」等提示时提示，不判对错；长度比默认英文译中文 0.2–1.5、中文译英文 0.8–4.0、其他 0.3–3.0。

    python -B parity.py input.json
    python -B test_parity.py

适用于逐段对齐后的译文核验，尤其适合跨页跨栏长文的自查。脚本不翻译、不改写译文，不核对公式内容与文献真伪；单位别名表有限（mg/毫克、mL/毫升、h/小时等），覆盖不到的进入 unit_check；源文为扫描件、公式为图片或文本层缺失时须先还原文本再运行。数字为人工编写或中文单位用法特殊时可能产生提示，均需回原文确认；结构错误以非零退出，先核对输入再重跑。
