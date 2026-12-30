from layout import run


def blk(bid, text, col, y, role="body"):
    return {"id": bid, "text": text, "column": col, "y": y, "role": role}


# 合成正常样例：两页双栏，标题与脚注为跨栏块，顺序与 y 一致，无重复页眉页脚
good = {"pages": [
    {"page": 1, "blocks": [
        blk("t1", "A Synthetic Example of Two Column Layout", 0, 10, "title"),
        blk("b1", "Abstract. We test a small synthetic document with two columns.", 0, 40, "abstract"),
        blk("b2", "First column paragraph ends here.", 1, 100),
        blk("b3", "Second paragraph in the first column ends here.", 1, 200),
        blk("b4", "Top of the second column starts with a capital letter.", 2, 100),
        blk("b5", "Bottom of the second column ends here.", 2, 300),
        blk("n1", "1 Department of Synthetic Studies.", 0, 900, "footnote"),
    ]},
    {"page": 2, "blocks": [
        blk("c1", "Second page column one starts here.", 1, 100),
        blk("c2", "Second page column two starts here.", 2, 100),
    ]},
]}
r = run(good)
assert r["issues"] == [], r["issues"]
assert r["furniture_candidates"] == []
assert r["stats"]["pages"] == 2 and r["stats"]["blocks"] == 9
assert r["stats"]["content_blocks"] == 9 and r["stats"]["furniture_blocks"] == 0
assert r["block_index"]["b4"] == {"page": 1, "order": 4, "column": 2, "y": 100}

# 异常样例一：页码回退、串栏、同栏 y 回退、块 id 重复、跨栏块错位
bad_order = {"pages": [
    {"page": 2, "blocks": [
        blk("y1", "The first listed page has a larger page number.", 1, 100),
    ]},
    {"page": 1, "blocks": [
        blk("x1", "Left column starts the page.", 1, 100),
        blk("x2", "Right column appears before the left column ends.", 2, 100),
        blk("x3", "Left column returns, so the column index goes back.", 1, 200),
        blk("x4", "Same column but a smaller y value.", 1, 150),
        blk("x1", "The identifier x1 is reused here.", 2, 250),
        blk("x5", "A spanning block placed after lower blocks.", 0, 50),
    ]},
]}
r = run(bad_order)
codes = [i["code"] for i in r["issues"]]
for code in ("page_order", "column_back", "y_back", "duplicate_id", "span_order"):
    assert code in codes, (code, codes)
assert codes.count("duplicate_id") == 1
assert r["block_index"]["x1"]["page"] == 1 and r["block_index"]["x1"]["order"] == 0
assert len(r["block_index"]) == 6

# 异常样例二：跨页重复页眉页脚候选、被当成正文的页眉、跨栏截断拼接、相邻重复段落
bad_furniture = {"pages": [
    {"page": 1, "blocks": [
        blk("h1", "Synthetic Journal of Layout, 2026, 12", 0, 10, "header"),
        blk("p1a", "The first paragraph is cut in the middle of a", 1, 100),
        blk("p1b", "sentence that continues from the other column.", 2, 100),
        blk("p1c", "A repeated paragraph appears here in full.", 2, 200),
        blk("p1d", "A repeated paragraph appears here in full.", 2, 260),
        blk("f1", "Page 1", 0, 950, "footer"),
    ]},
    {"page": 2, "blocks": [
        blk("h2", "Synthetic Journal of Layout, 2026, 13", 0, 10, "body"),
        blk("p2a", "The body starts a new paragraph properly.", 1, 100),
        blk("f2", "Page 2", 0, 950, "footer"),
    ]},
]}
r = run(bad_furniture)
codes = [i["code"] for i in r["issues"]]
assert codes.count("furniture_candidate") == 4, codes
assert codes.count("furniture_in_body") == 1, codes
assert codes.count("sentence_break") == 1, codes
assert codes.count("duplicate_text") == 1, codes
assert not any(c in codes for c in ("column_back", "y_back", "span_order", "duplicate_id"))
assert len(r["furniture_candidates"]) == 2
assert all(c["pages"] == [1, 2] for c in r["furniture_candidates"])
assert r["stats"]["content_blocks"] == 5 and r["stats"]["furniture_blocks"] == 4
assert r["stats"]["by_code"]["furniture_in_body"] == 1

# 跨页相邻块截断：前页不以句末标点收尾，后页以小写字母开头
cross = {"pages": [
    {"page": 1, "blocks": [blk("c1", "A paragraph runs to the page edge and", 1, 100)]},
    {"page": 2, "blocks": [blk("c2", "continues on the next page.", 1, 100)]},
]}
r = run(cross)
brk = [i for i in r["issues"] if i["code"] == "sentence_break"]
assert len(brk) == 1 and brk[0]["detail"]["cross_page"] is True

print("PASS layout")
