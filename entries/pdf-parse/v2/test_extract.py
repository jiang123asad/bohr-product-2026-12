import tempfile
from pathlib import Path

from anchors import run as run_anchors
from extract import (
    apply_furniture,
    detect_furniture,
    extract,
    furniture_key,
    furniture_summary,
    is_full_width,
    main,
    order_blocks,
    process_pages,
    split_text_blocks,
    zone_of,
)
from layout import run as run_layout

W, H = 600.0, 800.0


def blk(text, bbox, **extra):
    d = {"text": text, "bbox": bbox}
    d.update(extra)
    return d


def col_blk(text, x0, y0, width=240.0, height=60.0, bid=None):
    d = {"text": text, "bbox": [x0, y0, x0 + width, y0 + height]}
    if bid is not None:
        d["id"] = bid
    return d


# ---------------------------------------------------------------- 基础判定
assert furniture_key("Page 12 of 30") == furniture_key("page 7 of 30") == "page # of #"
assert furniture_key("  Synthetic   Journal 2026 ") == "synthetic journal #"
assert furniture_key("") == ""
assert zone_of([50, 20, 300, 34], H) == "header"
assert zone_of([50, 770, 300, 784], H) == "footer"
assert zone_of([50, 200, 300, 260], H) is None
assert zone_of(None, H) is None
assert zone_of([50, 20, 300, 34], None) is None
assert is_full_width([60, 20, 480, 60], W) is True
assert is_full_width([60, 20, 479, 60], W) is False
assert is_full_width([60, 20, 540, 60], None) is False

# ------------------------------------------- 双栏 + 通栏截断 + 块 id 与 y
raw = [
    blk("Right column after the table.", [320, 440, 570, 520]),
    blk("Left column first paragraph.", [50, 150, 290, 220]),
    blk("Table 1. Synthetic wide table.", [60, 320, 540, 420]),
    blk("A Synthetic Title", [60, 20, 540, 60]),
    blk("Right column first paragraph.", [320, 150, 570, 220]),
    blk("Abstract. Synthetic abstract text.", [60, 70, 540, 130]),
    blk("Left column after the table.", [50, 440, 290, 520]),
    blk("Left column second paragraph.", [50, 230, 290, 300]),
    blk("Right column second paragraph.", [320, 230, 570, 300]),
]
snapshot = [dict(b) for b in raw]
out = order_blocks(raw, W, H, page=3)
assert raw == snapshot, "order_blocks 不应修改入参"
assert [b["text"] for b in out] == [
    "A Synthetic Title",
    "Abstract. Synthetic abstract text.",
    "Left column first paragraph.",
    "Left column second paragraph.",
    "Right column first paragraph.",
    "Right column second paragraph.",
    "Table 1. Synthetic wide table.",
    "Left column after the table.",
    "Right column after the table.",
]
assert [b["id"] for b in out] == ["p3b%d" % i for i in range(9)]
assert [b["column"] for b in out] == [0, 0, 1, 1, 2, 2, 0, 1, 2]
assert [b["y"] for b in out] == [20, 70, 150, 230, 150, 230, 320, 440, 440]
assert set(out[0].keys()) == {"id", "text", "bbox", "column", "y", "role"}
assert all(b["role"] == "body" for b in out)
# 只传两个位置参数也可用（页宽用于判通栏），缺 id 时不编造 id
out2 = order_blocks([dict(b) for b in raw], W)
assert [b["column"] for b in out2] == [0, 0, 1, 1, 2, 2, 0, 1, 2]
assert all(b["id"] is None for b in out2)

# 单栏页：窄块成带、宽块为通栏；非法页宽按 y 排单栏；bbox 上下界反了会交换并取两位小数
single = [
    blk("Another full width paragraph.", [50, 300, 560, 360]),
    blk("A short indented line.", [50, 100, 150, 120]),
    blk("A full width single column paragraph.", [50, 180, 550, 240]),
]
out3 = order_blocks(single, W, page=1)
assert [b["text"] for b in out3] == [
    "A short indented line.",
    "A full width single column paragraph.",
    "Another full width paragraph.",
]
assert [b["column"] for b in out3] == [1, 0, 0]
assert [b["id"] for b in out3] == ["p1b0", "p1b1", "p1b2"]

no_width = order_blocks([blk("Second line of text.", [50, 200, 550, 260]),
                         blk("First line of text.", [50, 100, 550, 160])], None, page=1)
assert [b["text"] for b in no_width] == ["First line of text.", "Second line of text."]
assert [b["column"] for b in no_width] == [1, 1]
assert [b["y"] for b in no_width] == [100, 200]

flipped = order_blocks([blk("Reversed box block.", [290.123, 150.456, 50.789, 220.004])], W, page=1)
assert flipped[0]["bbox"] == [50.79, 150.46, 290.12, 220.0]
assert flipped[0]["column"] == 1 and flipped[0]["y"] == 150.46

# 缺 id、重复 id、空文本、非对象、无 bbox 文本流
messy = [
    {"text": "   ", "bbox": [50, 100, 200, 130]},
    "not a block",
    {"id": "x1", "text": "First block without a box.", "bbox": None},
    {"id": "x1", "text": "Second block with a duplicate id.", "bbox": None},
    {"text": "Third block missing its id.", "bbox": None},
]
out4 = order_blocks(messy, W, page=2)
assert len(out4) == 3
assert [b["id"] for b in out4] == ["x1", "p2b1", "p2b2"]
assert [b["column"] for b in out4] == [1, 1, 1]
assert [b["y"] for b in out4] == [10.0, 20.0, 30.0]
assert all(b["bbox"] is None for b in out4)
assert order_blocks([], W) == []
assert order_blocks([{"text": "  "}], W) == []
assert order_blocks(["bad"], W) == []

mixed = order_blocks([{"text": "No box here.", "bbox": None},
                      {"text": "Boxed block.", "bbox": [50, 100, 290, 160]}], W, page=1)
assert [b["text"] for b in mixed] == ["Boxed block.", "No box here."]
assert mixed[1]["column"] == 1 and mixed[1]["y"] == 110.0

# 已标 header/footer 的块按通栏处理（column=0），不参与分栏聚类
with_role = order_blocks([
    {"text": "Page 2", "bbox": [280, 770, 330, 784], "role": "footer"},
    {"text": "Left column text.", "bbox": [50, 200, 290, 260]},
    {"text": "Right column text.", "bbox": [320, 200, 570, 260]},
], W, page=2)
assert [b["text"] for b in with_role] == ["Left column text.", "Right column text.", "Page 2"]
assert [b["column"] for b in with_role] == [1, 2, 0]
assert [b["role"] for b in with_role] == ["body", "body", "footer"]

# ------------------------------------------------------------ 页眉页脚检测
LONG_TOP = ("A long running top line of more than eighty characters that must not be "
            "taken as a header on any page.")


def synthetic_page(pno, header_no):
    return {"page": pno, "width": W, "height": H, "blocks": [
        {"id": "h%d" % pno, "text": "Synthetic Journal of Layout, 2026, %d" % header_no, "bbox": [50, 20, 300, 34]},
        {"id": "s%d" % pno, "text": "Preprint under review.", "bbox": [50, 68, 200, 76]},
        {"id": "l%d" % pno, "text": LONG_TOP, "bbox": [50, 44, 550, 60]},
        {"id": "p%d" % pno, "text": "Body paragraph of page %d ends here." % pno, "bbox": [50, 200, 550, 280]},
        {"id": "f%d" % pno, "text": "Page %d" % pno, "bbox": [280, 770, 330, 784]},
    ]}


pages = [synthetic_page(1, 12), synthetic_page(2, 13), synthetic_page(3, 14)]
pages[0]["blocks"].insert(4, {"id": "m1", "text": "Unique short margin note.", "bbox": [50, 600, 200, 616]})
pages_snapshot = [list(pg["blocks"]) for pg in pages]
cands = detect_furniture(pages)
assert [list(pg["blocks"]) for pg in pages] == pages_snapshot, "detect_furniture 不应修改入参"
assert len(cands) == 9, cands
assert cands == sorted(cands, key=lambda c: (c["page"], c["index"]))
by = {(c["page"], c["index"]): c for c in cands}
foot_index = {pg["page"]: len(pg["blocks"]) - 1 for pg in pages}
for p in (1, 2, 3):
    head = by[(p, 0)]
    assert head["role"] == "header" and head["repeated_pages"] == [1, 2, 3]
    assert "zone_repeat" in head["reasons"] and head["block"] == "h%d" % p
    foot = by[(p, foot_index[p])]
    assert foot["role"] == "footer" and foot["repeated_pages"] == [1, 2, 3]
    assert "zone_repeat" in foot["reasons"]
    same = by[(p, 1)]
    assert same["role"] == "header" and same["text"] == "Preprint under review."
    assert same["reasons"] == ["same_position_repeat"] and same["repeated_pages"] == [1, 2, 3]
assert all(c["index"] not in (2, 3) for c in cands), "长文本与正文不应成为候选"
assert all(not (c["page"] == 1 and c["index"] == 4) for c in cands), "页中短文本不应成为候选"

summary = furniture_summary(cands)
assert len(summary) == 3
assert sorted(g["role"] for g in summary) == ["footer", "header", "header"]
assert all(g["repeated_pages"] == [1, 2, 3] for g in summary)
assert sorted(len(g["block_ids"]) for g in summary) == [3, 3, 3]

marked = apply_furniture(pages, cands)
assert marked is not pages
assert pages[0]["blocks"][0].get("role") is None
assert marked[0]["blocks"][0]["role"] == "header"
assert marked[0]["blocks"][0]["repeated_pages"] == [1, 2, 3]
assert marked[0]["blocks"][3]["role"] == "body"
assert "repeated_pages" not in marked[0]["blocks"][3]
assert marked[1]["blocks"][4]["role"] == "footer"

# 页中同文同位置重复（例如跨页重复的短正文）不算页眉页脚候选
mid_pages = [
    {"page": 1, "width": W, "height": H, "blocks": [
        {"id": "a1", "text": "Shared synthetic middle line.", "bbox": [50, 380, 250, 396]},
        {"id": "b1", "text": "Body one.", "bbox": [50, 200, 550, 260]}]},
    {"page": 2, "width": W, "height": H, "blocks": [
        {"id": "a2", "text": "Shared synthetic middle line.", "bbox": [50, 380, 250, 396]},
        {"id": "b2", "text": "Body two.", "bbox": [50, 200, 550, 260]}]},
]
assert detect_furniture(mid_pages) == []

# 无 bbox 文本流：流首、流末块参与判断，记 stream_edge
stream_pages = [
    {"page": i, "width": None, "height": None, "blocks": [
        {"id": None, "text": "Synthetic Journal of Layout, 2026, %d" % (11 + i), "bbox": None},
        {"id": None, "text": "Body paragraph for page %d." % i, "bbox": None},
        {"id": None, "text": "Page %d" % i, "bbox": None},
    ]} for i in (1, 2)
]
stream_cands = detect_furniture(stream_pages)
assert len(stream_cands) == 4
got = {(c["page"], c["role"], c["text"]) for c in stream_cands}
assert (1, "header", "Synthetic Journal of Layout, 2026, 12") in got
assert (2, "footer", "Page 2") in got
assert all("stream_edge" in c["reasons"] for c in stream_cands)

# ---------------------------------------- 流水线：提取稿直接喂 layout 与 anchors
raw_pages = [
    {"page": 1, "width": W, "height": H, "blocks": [
        {"text": "Synthetic Journal of Layout, 2026, 12", "bbox": [50, 20, 300, 34]},
        {"text": "A Synthetic Two Column Paper", "bbox": [60, 60, 540, 100]},
        {"text": "Abstract. We test synthetic blocks with a header and a footer.", "bbox": [60, 110, 540, 170]},
        col_blk("Left column paragraph one ends here.", 50, 200),
        col_blk("Left column paragraph two ends here.", 50, 280),
        col_blk("Right column paragraph one ends here.", 320, 200),
        col_blk("Right column paragraph two ends here.", 320, 280),
        {"text": "Table 1. A synthetic full width table.", "bbox": [60, 380, 540, 460]},
        col_blk("Left column paragraph three ends here.", 50, 500),
        col_blk("Right column paragraph three ends here.", 320, 500),
        {"text": "Page 1", "bbox": [280, 770, 330, 784]},
    ]},
    {"page": 2, "width": W, "height": H, "blocks": [
        {"text": "Synthetic Journal of Layout, 2026, 13", "bbox": [50, 20, 300, 34]},
        col_blk("Second page left column ends here.", 50, 200),
        col_blk("Second page right column ends here.", 320, 200),
        {"text": "Page 2", "bbox": [280, 770, 330, 784]},
    ]},
]
pages_out, cands_out, warns_out = process_pages(raw_pages)
assert warns_out == [], warns_out
assert [b["id"] for b in pages_out[0]["blocks"]] == ["p1b%d" % i for i in range(11)]
assert [b["id"] for b in pages_out[1]["blocks"]] == ["p2b%d" % i for i in range(4)]
assert [b["text"] for b in pages_out[0]["blocks"]][:4] == [
    "Synthetic Journal of Layout, 2026, 12",
    "A Synthetic Two Column Paper",
    "Abstract. We test synthetic blocks with a header and a footer.",
    "Left column paragraph one ends here.",
]
assert [b["column"] for b in pages_out[0]["blocks"]] == [0, 0, 0, 1, 1, 2, 2, 0, 1, 2, 0]
assert [b["column"] for b in pages_out[1]["blocks"]] == [0, 1, 2, 0]
assert pages_out[0]["blocks"][0]["role"] == "header"
assert pages_out[0]["blocks"][10]["role"] == "footer"
assert pages_out[1]["blocks"][3]["role"] == "footer"
assert len(cands_out) == 4
# 第二遍排序后，候选的 block 与 index 应指向最终阅读顺序中的页块（页首页尾）
assert [(c["page"], c["block"], c["index"]) for c in cands_out] == [
    (1, "p1b0", 0), (1, "p1b10", 10), (2, "p2b0", 0), (2, "p2b3", 3)]

all_blocks = [b for pg in pages_out for b in pg["blocks"]]
blocks_json = {
    "pdf": "synthetic.pdf",
    "page_count": len(pages_out),
    "backend": "pymupdf",
    "pages": pages_out,
    "furniture": furniture_summary(cands_out),
    "stats": {"pages": len(pages_out), "blocks": len(all_blocks),
              "chars": sum(len("".join(b["text"].split())) for b in all_blocks)},
    "warnings": warns_out,
}
lr = run_layout(blocks_json)
codes = [i["code"] for i in lr["issues"]]
assert set(codes) <= {"furniture_candidate"}, codes
assert "furniture_in_body" not in codes
assert lr["stats"]["furniture_blocks"] == 4
assert all(i["block"] in ("p1b0", "p1b10", "p2b0", "p2b3") for i in lr["issues"]), lr["issues"]

ar = run_anchors(blocks_json)
assert ar["issues"] == [], ar["issues"]
assert ar["gaps"] == [] and ar["uncertain"] == []
assert ar["coverage"]["text"]["total"] == len(all_blocks) == 15
assert ar["coverage"]["text"]["located"] == 15 and ar["coverage"]["text"]["resolved"] == 15
assert ar["stats"]["pages"] == 2

# 页块模式也能查出坏块；普通清单模式的原有判定不变
bad_blocks = {"page_count": 1, "pages": [{"page": 2, "blocks": [
    {"id": "p2b0", "text": "First block.", "bbox": None, "column": 1, "y": 10, "role": "body"},
    {"id": "p2b0", "text": "Duplicate id block.", "bbox": None, "column": 1, "y": 20, "role": "body"},
    {"id": "p2b2", "text": "   ", "bbox": None, "column": 1, "y": 30, "role": "body"},
]}]}
bad_codes = [i["code"] for i in run_anchors(bad_blocks)["issues"]]
for code in ("duplicate_id", "page_out_of_range", "empty_not_unresolved"):
    assert code in bad_codes, (code, bad_codes)
plain = run_anchors({"page_count": 1, "text": []})
assert "required_missing" in [i["code"] for i in plain["issues"]]

# ------------------------------------------------------------ 文本回退切块
assert split_text_blocks("First paragraph line one\ncontinues.\n\nSecond paragraph.") == [
    "First paragraph line one continues.", "Second paragraph."]
assert split_text_blocks("A synthe-\ntic example.\n\nNext one.") == ["A synthetic example.", "Next one."]
assert split_text_blocks("First sentence ends here.\nSecond sentence starts upper.\ncontinues in lowercase.") == [
    "First sentence ends here.", "Second sentence starts upper. continues in lowercase."]
assert split_text_blocks("   \n\n ") == []

# ------------------------------------------------------------ 错误提示路径
try:
    extract("__missing_synthetic__.pdf")
    raise AssertionError("extract 应在文件不存在时退出")
except SystemExit as exc:
    msg = str(exc.code)
    assert "pdf-text-tool" in msg and "layout.py" in msg and "PyMuPDF" in msg, msg

try:
    main([])
    raise AssertionError("main 应在缺少参数时退出")
except SystemExit as exc:
    assert "用法" in str(exc.code)

try:
    with tempfile.TemporaryDirectory() as tmp:
        fake = Path(tmp) / "not_really.pdf"
        fake.write_bytes(b"this is not a pdf file")
        try:
            extract(fake)
            raise AssertionError("extract 应在坏 PDF 上退出")
        except SystemExit as exc:
            msg = str(exc.code)
            assert "pdf-text-tool" in msg and "layout.py" in msg, msg
except OSError:
    pass

print("PASS extract")
