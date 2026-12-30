from anchors import run

CATS = ("text", "sections", "tables", "figures", "equations", "references")


def cov_ok(c):
    return c["total"] > 0 and c["located"] == c["total"] and c["resolved"] == c["total"]


# 合成正常样例：六类元素齐全，定位有效，表行列一致，公式与图引用成对
good = {
    "page_count": 4,
    "required": ["text", "text:title", "text:abstract", "sections", "tables", "figures", "equations", "references"],
    "text": [
        {"id": "t1", "page": 1, "block": "b1", "kind": "title", "status": "resolved", "text": "A Synthetic Study of Parsing"},
        {"id": "t2", "page": 1, "block": "b2", "kind": "abstract", "status": "resolved", "text": "We test a small synthetic document."},
        {"id": "t3", "page": 2, "block": "b1", "kind": "body", "status": "resolved", "text": "Figure 1 shows the layout and Eq. (1) gives the rule."},
    ],
    "sections": [
        {"id": "s1", "page": 2, "block": "b2", "level": 1, "title": "1 Introduction", "status": "resolved"},
    ],
    "tables": [
        {"id": "T1", "page": 3, "block": "b1", "status": "resolved", "header": ["Method", "n"],
         "rows": [["A", "3"], ["B", "4"]]},
    ],
    "figures": [
        {"id": "F1", "page": 3, "block": "b3", "label": "Figure 1", "caption": "Figure 1. Synthetic layout overview.",
         "status": "resolved"},
    ],
    "equations": [
        {"id": "E1", "page": 2, "block": "b3", "number": "(1)", "latex": "x = y + 1", "status": "resolved"},
    ],
    "equation_refs": [
        {"number": "Eq. (1)", "page": 2, "block": "b1"},
    ],
    "references": [
        {"id": "R1", "page": 4, "block": "b1", "status": "resolved", "text": "Doe J. Synthetic paper. 2026."},
    ],
}
r = run(good)
assert r["issues"] == [], r["issues"]
assert r["gaps"] == [] and r["uncertain"] == []
for c in CATS:
    assert cov_ok(r["coverage"][c]), (c, r["coverage"][c])
assert r["coverage"]["text"]["required"] is True and r["coverage"]["figures"]["total"] == 1
assert r["stats"]["elements"] == 8 and r["stats"]["pages"] == 4

# 异常样例一：越界页、缺定位、空字符串冒充已解析、状态缺失或非法、id 重复、表行格数不符、缺表头
bad_anchor = {
    "page_count": 3,
    "required": ["text", "tables"],
    "text": [
        {"id": "t1", "page": 0, "block": "b1", "status": "resolved", "text": "Page zero is out of range."},
        {"id": "t2", "page": 1, "block": "", "status": "resolved", "text": "No locator."},
        {"id": "t3", "page": 1, "block": "b3", "status": "resolved", "text": "   "},
        {"id": "t4", "page": 1, "block": "b4", "text": "Status is missing."},
        {"id": "t5", "page": 1, "block": "b5", "status": "done", "text": "Status word is not allowed."},
        {"id": "t1", "page": 2, "block": "b6", "status": "resolved", "text": "Duplicate identifier."},
    ],
    "tables": [
        {"id": "T1", "page": 2, "block": "b1", "status": "resolved", "header": ["A", "B"],
         "rows": [["1", "2"], ["3"]]},
        {"id": "T2", "page": 2, "block": "b2", "status": "resolved", "rows": [["1", "2"]]},
    ],
}
r = run(bad_anchor)
codes = [i["code"] for i in r["issues"]]
for code in ("page_out_of_range", "missing_locator", "empty_not_unresolved", "missing_status",
             "invalid_status", "duplicate_id", "row_width", "header_missing"):
    assert code in codes, (code, codes)
assert r["gaps"] == [], r["gaps"]
assert r["coverage"]["text"]["located"] == 4 and r["coverage"]["text"]["resolved"] == 4
assert r["coverage"]["tables"]["total"] == 2

# 异常样例二：公式与图引用不成对、题注与编号不符、未引用元素、必需类别或类型缺失、正确标注 unresolved
bad_refs = {
    "page_count": 5,
    "required": ["text", "text:title", "references", "figures", "equations"],
    "text": [
        {"id": "b1", "page": 1, "block": "b1", "kind": "body", "status": "resolved",
         "text": "We refer to Figure 1 and Figure 9 plus Eq. (2)."},
        {"id": "b2", "page": 1, "block": "b2", "kind": "body", "status": "unresolved",
         "reason": "scan is unreadable", "text": ""},
    ],
    "sections": [],
    "tables": [],
    "figures": [
        {"id": "F1", "page": 2, "block": "b1", "label": "Figure 1", "caption": "Figure 1. Valid caption.",
         "status": "resolved"},
        {"id": "F2", "page": 2, "block": "b2", "label": "Figure 2",
         "caption": "Figure 3. Caption number does not match the label.", "status": "resolved"},
    ],
    "equations": [
        {"id": "E1", "page": 3, "block": "b1", "number": "(1)", "latex": "a = b", "status": "resolved"},
        {"id": "E2", "page": 3, "block": "b2", "number": "(2)", "latex": "c = d", "status": "resolved"},
    ],
    "equation_refs": [
        {"number": "(2)", "page": 1, "block": "b1"},
        {"number": "Eq. (5)", "page": 1, "block": "b1"},
    ],
    "references": [],
}
r = run(bad_refs)
codes = [i["code"] for i in r["issues"]]
assert "caption_mismatch" in codes, codes
assert "dangling_equation_ref" in codes, codes
assert "dangling_figure_ref" in codes, codes
assert "empty_not_unresolved" not in codes, codes
gaps = {(g["kind"], g.get("category"), g.get("text_kind")) for g in r["gaps"]}
assert ("category", "references", None) in gaps, gaps
assert ("text_kind", "text", "title") in gaps, gaps
unc = {(u["kind"], u["id"]) for u in r["uncertain"]}
assert ("text", "b2") in unc, unc
assert ("figure", "F2") in unc, unc
assert ("equation", "E1") in unc, unc
assert ("equation", "E2") not in unc
assert ("figure", "F1") not in unc
assert r["coverage"]["text"]["unresolved"] == 1
assert r["coverage"]["references"]["required"] is True and r["coverage"]["references"]["total"] == 0

print("PASS anchors")
