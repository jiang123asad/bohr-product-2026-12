# 术语表、术语锁定与双语对照装配

Python 3.10+ 标准库，离线运行。把此目录作为 Skill 加载，脚本可在本目录单独调用。每个 test_ 文件中含完整的合成输入与预期条件，可复制并改为自己的合法输入。命令行以 UTF-8 JSON 文件为参数，结果以 UTF-8 JSON 输出到标准输出。原始资料和正式数据不随包提供；文中示例与测试均为合成数据，不代表正式案例。更换来源或规则需保留版本并重新测试。

推荐流程：glossary.py 抽候选术语并校验术语表 → 人工确认译名后写入 /app/work/glossary.json → 按段号逐段翻译，形成带原文与译文的 segments → term_lock.py 与 parity.py 检查并逐条修正 → 把术语表、segments 与两份检查输出（flags）交给 assemble.py 装配双语对照 markdown 附件。

## glossary.py

输入 JSON 为 {"title": "标题", "abstract": "摘要", "sections": [{"id": "P1", "section": "body", "text": "原文"}], "glossary": {"英文术语": "中文译名"}}。title、abstract、sections、glossary 均可缺省；sections 项可用 src 或 source 代替 text，section 缺省为 unknown，列表项可为纯字符串。glossary 的值也可写成 {"zh": "译名"}。脚本把 title、abstract 与各段 text 合并后抽取候选术语，共六类 kind：acronym 为全大写缩写（至少 2 个字母，过滤 THE、AND、RESULTS 等常见全大写词与罗马数字）；phrase 为连续首字母大写的多词短语（2–4 词，去掉 The、In、Results 等句首词）；hyphenated 为连字符术语（如 X-ray、high-resolution）；greek 为希腊字母及带希腊字母前缀的写法（如 α、β、κ、α-Fe2O3）；formula 为含数字、内部小写或电荷的元素化学式（如 SiO2、TiO2、Al2O3、NaCl、NH4+，按元素表解析，排除普通单词）；long_form 为括号内缩写对应的全称（如 "X-ray diffraction (XRD)" 记全称 X-ray diffraction 与缩写 XRD）。

输出 candidates 每条含 term、count、sections、kind：count 为该术语在全部文本中的出现次数，sections 为出现它的分区（title、abstract 或各段 section），按出现次数降序、同频按 kind 与词形排序；短语、连字符与全称按大小写不敏感归并，取出现最多的写法为 term。glossary_issues 校验给定术语表，每条含 kind 与 term：empty_term 为空白词条，empty_translation 为 zh 为空，duplicate_en 为仅大小写或空白不同的重复条目（译名相同），case_variant_conflict 为大小写变体译名不一致（附 terms 与 translations），unused_term 为未被原文使用的条目（附 translation）。summary 给出 texts、characters、sections、candidates、by_kind、pairs（{short, long, count, sections}）、glossary_terms、glossary_checked、glossary_used、glossary_unused、glossary_issue_count。

    python -B glossary.py input.json
    python -B test_glossary.py

适用于翻译前建立和校对术语表，也可用于检查给定术语表的空译、重复与未使用条目。脚本不翻译、不判断译名优劣，只按规则抽候选；标题式大小写、全大写排版与复合化学式仍可能带来噪声或漏项，括号配对为启发式（按首字母与缩写匹配），所有候选与问题都需人工确认后再写入 /app/work/glossary.json。没有提供任何原文时 glossary_checked 为 false，不检查未使用条目。JSON 无法解析或 glossary/sections 类型不符时以非零退出，先核对输入版本与结构再重跑。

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

## assemble.py

输入 JSON 为 {"glossary": {"英文术语": "中文译名"}, "segments": [{"id": "P1", "section": "body", "src": "原文", "tgt": "译文", "basis": "译法依据"}], "flags": {"term_lock": {term_lock.py 输出}, "parity": {parity.py 输出}}}。glossary、basis 与 flags 均可缺省；segments 的 src/tgt 可用 source/target/translation 代替，id 缺省按 S1、S2 顺延，section 缺省为 unknown；flags 的两个子项可只给其一。

输出 markdown 按 segments 顺序逐段给出 `## [段号]（section）`、`原文：…`、`译文：…`，有 basis 时加 `依据：…`；tgt 为空或只有空白时该段改标 `未译：缺 tgt`，若 flags 中该段有 missing_target 或 empty_target，则追加 `；flags 标记 来源.桶.类型`（如 parity.issues.empty_target）；段内换行合并为空格，空原文记 `（空）`。段后列「锁定术语表」（`- 英文 → 中文`），文末「待人工确认」按段号顺序逐条列出 term_lock 的 violations/input_issues 与 parity 的 issues/review，每条带段号与 section，形如 `- [P2]（body） parity · review · negation_check：groups=negation；matched=was not`；没有段号的条目（如 order_mismatch）记 `[—]`。term_lock 的 conflicts 不重复列出，其信息已由 violations 覆盖。summary 给出 segments、translated、untranslated、flagged（待人工确认清单涉及的段数，按段号去重；无段号的条目与未知段号不计入）。

    python -B assemble.py input.json
    python -B test_assemble.py

适用于核验之后生成可读的双语对照附件，可把输出 markdown 保存到 /app/output 并写入 result.json。脚本不翻译、不改写、不补造译文，只装配输入中已有的 tgt；不核对 flags 与 segments 是否来自同一版本，重跑 term_lock.py 或 parity.py 后应把最新输出一并传入；flags 中的字段按原样以 key=value 呈现，不翻译字段名。segments 非列表或含非对象项、glossary/flags 类型不符时以非零退出，先核对输入再重跑；缺 tgt 的段按未译处理不报错，未知段号的 flags 仍会列入清单但不计入 flagged。
