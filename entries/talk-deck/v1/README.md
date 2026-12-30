# 页级主张与成稿技术核对

Python 3.10+，脚本只依赖标准库，离线运行，不联网；原始资料、模板、成稿和正式数据不随包提供。输入文件由使用者在工作区按本说明组织。示例均为合成演练，不代表正式案例结论或评分。命令行以 UTF-8 JSON 文件为参数，结果写到标准输出。

    python -X utf8 -B test_claims.py
    python -X utf8 -B test_deck_probe.py

## 综合口径

`claims.py` 在制作前检查页计划，`deck_probe.py` 在保存后检查真实 PPTX。两者都只处理规则明确、可自动判断的项目，不能证明论文解读、证据语义或版面观感正确。先在 /app/work 写页计划，生成或修改原生初版，再回读成稿；发现异常时回到原件、实际页面和 Office 渲染结果处理，不把“脚本通过”当作验收完成。

## claims.py

输入是一个页计划 JSON。`brief` 给总时长、页数上限、听众与必留项；`source_numbers` 给原值；`slides` 按页给单一主张、要点、证据定位、备注和讲述秒数。

    python -B /skills/weekly-skill/claims.py /app/work/claims-plan.json

最小结构如下，内容为合成演练：

```json
{
  "brief": {
    "duration_s": 90,
    "max_slides": 3,
    "audience": "synthetic methods seminar",
    "must_keep": ["methods", {"role": "conclusion"}, {"page": 2}]
  },
  "source_numbers": ["N=30", "12%", "Fig. 2", "Table 1"],
  "slides": [
    {
      "no": 1,
      "role": "question",
      "title": "Synthetic question",
      "claim": "The synthetic cohort included 30 cases and was used to test whether the marker predicted response.",
      "bullets": ["This is a synthetic design only."],
      "evidence": {"section": "Introduction"},
      "numbers": ["30"],
      "notes": "Frame the question, define response, and avoid claiming clinical utility.",
      "seconds": 30
    }
  ]
}
```

字段与约束：

- `brief.duration_s`：正数，所有页面 `seconds` 的合计不得超过它；每页都要有正数 `seconds`。
- `brief.max_slides`：正整数，`slides` 数量不得超过它。
- `brief.audience`：写入计划供人工核对，脚本不判断其适配性。
- `brief.must_keep`：可写角色字符串、页码整数，或 `{"role": ...}`、`{"page": ...}`、`{"title": ...}`、`{"claim": ...}`。字符串匹配角色，或作为文本出现在标题、主张、页码中；对象内各字段同时满足才算命中。
- `source_numbers`：两种形式。数组表示全局原值；对象表示“定位器到原值列表”的映射，例如 `{"Fig. 2": ["12%", "2"], "Table 1": ["1"]}`。映射未命中时只尝试键 `"*"`；定位器比较忽略空白和大小写。
- `slides[].no`：正整数页号，不得重复。
- `slides[].role`：页面角色，例如 question、methods、result、conclusion、limitation。
- `slides[].claim`：有且仅有一句主张。句数按终止标点切分，并对 `Fig.`、`Eq.`、`et al.` 等常见缩写做简单屏蔽；小数点和分号不单独断句。
- `slides[].evidence`：对象，至少有一个非空的 `fig`、`table`、`section`、`page` 定位值；值可为字符串、数字或列表。定位只机械校验非空，图号是否真的指向正确原图需人工核对。
- `slides[].bullets`：字符串数组；超过 6 条、单条超过 120 字会提示。阈值是密度提醒，不是模板字号规则。
- `slides[].notes`：非空字符串。备注与屏幕文字的最长公共子串达到 24 字且占备注 45%，或英文词与中文二元组重叠达到备注词元的 55%（备注至少 8 个词元）时，提示重复度过高。该启发式会漏掉改写重复，也会误报必要的术语复述，需人工判断。
- `slides[].numbers`：可选的核对清单，供人阅读；脚本实际扫描 `title`、`claim`、`bullets`，不扫描备注和 `evidence`。
- `slides[].seconds`：每页讲述秒数。

数字核对的规则：提取屏幕文字中的有符号整数、小数、千分位和科学计数法；统一千分位、全角负号和正号后，与 `source_numbers` 或该页 `evidence` 定位器对应的原值比较。`30` 与 `30.0` 视为同一数值；`12` 与 `12%` 只比较数值，不校验单位。找不到的数字逐条列在 `issues.numbers`。字号、样本量、图号、页码只要作为独立数字出现在标题、主张或要点中，也按此规则核对，因此应把必要标识纳入原值清单或从屏幕正文移入证据和备注。

输出字段：

```json
{
  "ok": true,
  "summary": {
    "slide_count": 3,
    "max_slides": 3,
    "duration_s": 90,
    "total_seconds": 90,
    "seconds_remaining": 0,
    "pages_without_valid_seconds": [],
    "source_number_count": 4,
    "unknown_number_count": 0,
    "notes_repeat_pages": [],
    "must_keep_total": 3,
    "must_keep_missing": [],
    "issue_count": 0
  },
  "issues": {
    "structure": [],
    "time": [],
    "claim": [],
    "evidence": [],
    "numbers": [],
    "density": [],
    "notes": [],
    "must_keep": []
  },
  "issue_counts": {}
}
```

`ok` 为真表示未触发规则问题。`issues` 按八类固定输出，每条含 `code`、中文 `message`，并按需带 `page`、数字值、字数、句数等明细；`issue_counts` 是各类计数。`summary` 汇总页数、时间、数字、备注和必留项状态。

适用条件：已有逐页计划，且来源原值可整理成数组或按定位器映射；适合生成前预检、改稿后的回归。限制：不读论文、模板或 PPTX，不判断主张是否被来源支持，不核对单位、图表分图、统计显著性、引用上下文和讲述节奏；英文句点缩写表有限，中文分号不拆句。异常处理：字段缺失、类型错误、空备注、缺失证据、未知数字、超时和超页数均进入 `issues`，不会因这些常见错误中断；发现任何问题，命令打印完整 JSON 后返回 1，应逐条修正后重跑。输入 JSON 无法读取或语法错误时按 Python 报错修正文件。不要用空数组或删页面来规避检查而不回看任务单。

## deck_probe.py

输入是一个探测配置 JSON，`pptx` 为必填路径；`claims_plan` 可为内嵌计划对象或计划 JSON 路径，计划须含 `slides` 数组；也可用 `plan_path` 指定文件。页数优先取 `claims_plan`，其次 `plan_path`，最后才用 `expected_slides`。

    python -B /skills/weekly-skill/deck_probe.py /app/work/deck-probe.json

合成演练示例：

```json
{
  "pptx": "/app/output/presentation.pptx",
  "claims_plan": "/app/work/claims-plan.json",
  "max_chars_per_slide": 450
}
```

也可内嵌计划并直接给预期页数：

```json
{
  "pptx": "/app/work/synthetic.pptx",
  "claims_plan": {"slides": [{"no": 1}, {"no": 2}]},
  "max_chars_per_slide": 450
}
```

脚本用 `zipfile`、`xml.etree.ElementTree` 直接读取 OOXML，不依赖 python-pptx。检查内容：

- 文件存在且能作为 ZIP 打开，CRC 可校验；`[Content_Types].xml`、`_rels/.rels`、`ppt/presentation.xml`、presentation 关系文件等关键部件存在且可解析。
- `p:sldIdLst` 的页数与计划一致；幻灯片关系、notesSlide 关系、图片等内部关系都能在包内解析到目标。
- 每页有原生标题占位符（`title` 或 `ctrTitle`）且文字非空。
- 每页有 notesSlide 关系、对应部件存在且提取文本非空。
- 扫描页内与备注中的模板提示文字，例如“单击此处添加文本”“点击此处”“Click to add”“Click to edit Master”“Lorem ipsum”；空占位符本身不算残留文字。
- 去除空白后的单页文本字符数超过 `max_chars_per_slide`（默认 450）时给出密度提示。
- 统计 `p:pic` 图片对象、`ppt/media/` 媒体文件、关系总数与断链；页面中的 `r:id`、`r:embed`、`r:link` 等引用若在对应 `.rels` 中找不到会提示。

输出字段：

```json
{
  "ok": true,
  "summary": {
    "file": "/app/output/presentation.pptx",
    "exists": true,
    "bytes": 5366,
    "zip_ok": true,
    "zip_crc_ok": true,
    "core_parts_ok": true,
    "slide_count": 2,
    "slides_probed": 2,
    "expected_slides": 2,
    "slides_with_notes": 2,
    "slides_with_title_text": 2,
    "placeholder_hit_count": 0,
    "max_slide_chars": 34,
    "max_slide_chars_page": 1,
    "max_chars_per_slide": 450,
    "picture_count": 1,
    "media_file_count": 1,
    "relationship_count": 8,
    "broken_relationship_count": 0,
    "issue_count": 0
  },
  "slides": [
    {
      "no": 1,
      "part": "ppt/slides/slide1.xml",
      "probe": "ok",
      "title": "Synthetic title one",
      "has_title_placeholder": true,
      "chars": 34,
      "has_notes": true,
      "notes_chars": 40,
      "notes_part": "ppt/notesSlides/notesSlide1.xml",
      "picture_count": 1,
      "placeholder_hits": []
    }
  ],
  "issues": {
    "package": [],
    "plan": [],
    "slides": [],
    "titles": [],
    "placeholders": [],
    "density": [],
    "notes": [],
    "media": [],
    "config": []
  },
  "issue_counts": {}
}
```

`slides` 逐页给出实际标题、字符数、备注状态、图片数和占位提示；`issues` 按九类固定输出，断链问题会带关系 ID、源部件、目标与解析后的路径。`summary` 用于快速判断容器、页数、备注、标题、媒体和密度状态。

适用条件：已保存为 `.pptx` 的真实 OOXML 包；适合生成后、重排后和导出前的技术回归。限制：只验证包结构与少数文本阈值，不等同于 PowerPoint 打开、播放、修复对话框、字体替换、母版继承、占位符几何、对象遮挡或真正视觉溢出；不读取图表内嵌数据、版式、主题和公式语义。字符数阈值只是粗略提示。标题必须使用原生占位符是本 Skill 的选择，若任务明确允许标题文本框，应先记录例外再解读 `titles` 提示。最小合成测试包不含完整母版和版式，不能当作可放映模板。异常处理：缺文件、非 ZIP、CRC 错误、缺关键部件、XML 解析失败、缺页、缺标题、空备注、模板残留、超字数和断链都会进入 `issues` 并保持 JSON 可解析；无法继续时也返回带 `issue_counts` 的结果。命令行发现 `ok` 为假时打印 JSON 后返回 1。需修复后重跑，涉及版式、字体和视觉的问题另用实际 Office 渲染器逐页复核。

## 测试与维护

`test_claims.py` 用三页合成计划覆盖有效样例、定位器映射、超页数、总时长、缺少秒数、空或双句主张、缺证据、未知数字、要点过密、空备注、备注照抄、必留角色和页码。`test_deck_probe.py` 在临时目录用 `zipfile` 现场写出最小 PPTX，覆盖标题、备注、占位残留、字数和关系检查，并注入空备注、空标题、模板提示、超字数、页数不符、缺媒体、缺关系文件、坏 ZIP 和缺文件。测试不提交二进制文件，也不访问正式案例。

    python -X utf8 -B test_claims.py
    python -X utf8 -B test_deck_probe.py

修改阈值、占位提示词或关系判断时，先补对应合成样例，再重跑两个测试。真实模板、真实论文和平台正式数据只在任务运行时读取，不复制进本包。
