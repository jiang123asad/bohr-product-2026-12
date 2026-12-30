"""Regression tests for assemble.py using synthetic (non-official) samples."""
from assemble import run

sample = {
    "glossary": {"catalyst": "催化剂", "yield": "产率", "XRD": {"zh": "X射线衍射"}},
    "segments": [
        {"id": "T1", "section": "title", "src": "Catalyst yield by X-ray diffraction", "tgt": "X射线衍射测定的催化剂产率", "basis": "术语表锁定"},
        {"id": "T2", "section": "body", "src": "The catalyst was reused 3 times.", "tgt": "该催化剂被重复使用。"},
        {"id": "T3", "section": "body", "src": "The yield reached 80%.", "tgt": "   "},
        {"id": "T4", "section": "caption", "src": "Fig. 1. Yield of the catalyst.", "tgt": "图1. 催化剂收率。"},
        {"id": "T5", "section": "conclusion", "src": "The catalyst yield was stable.", "tgt": "催化剂产率保持稳定。"},
    ],
    "flags": {
        "term_lock": {
            "input_issues": [],
            "violations": [
                {"kind": "missing_expected", "id": "T4", "section": "caption", "term": "yield", "expected": "产率", "found": ["收率"], "level": "violation"},
                {"kind": "unexpected_render", "id": "T3", "section": "body", "term": "yield", "expected": "产率", "found": ["产率"], "level": "hint"},
            ],
            "conflicts": [
                {"term": "yield", "expected": "产率", "renderings": [{"rendering": "收率", "ids": ["T4"], "sections": ["caption"]}], "ids": ["T4"], "sections": ["caption"]},
            ],
        },
        "parity": {
            "issues": [
                {"kind": "missing_number", "id": "T2", "missing": ["3"]},
                {"kind": "empty_target", "id": "T3"},
                {"kind": "order_mismatch", "detail": {"index": 0, "source_id": "T2", "target_id": "T1"}},
            ],
            "review": [
                {"kind": "negation_check", "id": "T5", "groups": ["negation"], "matched": ["was stable"]},
            ],
        },
    },
}

r = run(sample)
md = r["markdown"]
assert set(r) == {"markdown", "summary"}
assert r["summary"] == {"segments": 5, "translated": 4, "untranslated": 1, "flagged": 4}, r["summary"]
assert md.startswith("# 双语对照\n")

# blocks in segment order
heads = ["## [T1]（title）", "## [T2]（body）", "## [T3]（body）", "## [T4]（caption）", "## [T5]（conclusion）"]
pos = [md.find(h) for h in heads]
assert all(p >= 0 for p in pos), pos
assert pos == sorted(pos)
blocks = {}
for part in md.split("\n## ")[1:]:
    head, _, body = part.partition("\n")
    blocks[head] = body

# translated segment: source, target and basis
t1 = blocks["[T1]（title）"]
assert "原文：Catalyst yield by X-ray diffraction" in t1
assert "译文：X射线衍射测定的催化剂产率" in t1
assert "依据：术语表锁定" in t1
assert "依据：" not in blocks["[T2]（body）"]

# untranslated segment: no invented translation, reason from flags and missing tgt
t3 = blocks["[T3]（body）"]
assert "原文：The yield reached 80%." in t3
assert "译文：" not in t3
assert "未译：缺 tgt；flags 标记 parity.issues.empty_target" in t3, t3

# glossary block keeps the given order and never invents entries
gl = blocks["锁定术语表"]
assert gl.index("- catalyst → 催化剂") < gl.index("- yield → 产率") < gl.index("- XRD → X射线衍射")

# checklist: every flag issue is listed with its segment id and order follows segments
check = blocks["待人工确认"]
assert "- [T2]（body） parity · issues · missing_number：missing=3" in check
assert "- [T5]（conclusion） parity · review · negation_check：groups=negation；matched=was stable" in check
assert "- [T3]（body） parity · issues · empty_target" in check
assert "- [T4]（caption） term_lock · violations · missing_expected（violation）：term=yield；expected=产率；found=收率" in check, check
assert "- [T5]（conclusion） parity · review · negation_check：groups=negation；matched=was stable" in check
assert "- [—] parity · issues · order_mismatch：detail=" in check
assert "conflict" not in check and "conflicts" not in check
order = [
    check.index("[T2]（body） parity · issues · missing_number"),
    check.index("[T3]（body） parity · issues · empty_target"),
    check.index("[T4]（caption） term_lock · violations · missing_expected"),
    check.index("[T5]（conclusion） parity · review · negation_check"),
    check.index("[—] parity · issues · order_mismatch"),
]
assert order == sorted(order)
assert md.rstrip().splitlines()[-1] == check.rstrip().splitlines()[-1]

# flags optional: untranslated segments still marked, checklist shows none
r2 = run({
    "glossary": {"catalyst": "催化剂"},
    "segments": [
        {"id": "A1", "section": "body", "src": "Catalyst.", "tgt": ""},
        {"id": "A2", "section": "body", "src": "Yield.", "tgt": "产率。"},
    ],
})
assert r2["summary"] == {"segments": 2, "translated": 1, "untranslated": 1, "flagged": 0}
assert "未译：缺 tgt" in r2["markdown"]
assert "## 待人工确认\n（无）" in r2["markdown"]
assert "译文：" not in r2["markdown"].split("## [A1]（body）")[1].split("## [A2]（body）")[0]

# missing glossary, missing ids, legacy source/target keys, multi-line text
r3 = run({
    "segments": [
        {"section": "body", "source": "Line one\nline two.", "target": "第一行\r\n第二行。"},
        {"section": "caption", "src": "", "tgt": None},
    ],
})
assert r3["summary"] == {"segments": 2, "translated": 1, "untranslated": 1, "flagged": 0}
md3 = r3["markdown"]
assert "## [S1]（body）" in md3 and "## [S2]（caption）" in md3
assert "原文：Line one line two." in md3 and "译文：第一行 第二行。" in md3
assert "原文：（空）" in md3
assert "## 锁定术语表\n（无）" in md3

# missing_target from parity is surfaced as the untranslated reason
r4 = run({
    "segments": [{"id": "M1", "section": "body", "src": "Text.", "tgt": ""}],
    "flags": {"parity": {"issues": [{"kind": "missing_target", "id": "M1"}], "review": []}},
})
assert "未译：缺 tgt；flags 标记 parity.issues.missing_target" in r4["markdown"]
assert r4["summary"]["flagged"] == 1

# unknown segment id in flags is still listed, but not counted as a flagged segment
r5 = run({
    "segments": [{"id": "K1", "section": "body", "src": "Text.", "tgt": "文本。"}],
    "flags": {"term_lock": {"violations": [{"kind": "missing_expected", "id": "ZZ", "term": "t", "expected": "甲", "found": [], "level": "violation"}]}},
})
assert "- [ZZ] term_lock · violations · missing_expected（violation）：term=t；expected=甲；found=无" in r5["markdown"]
assert r5["summary"] == {"segments": 1, "translated": 1, "untranslated": 0, "flagged": 0}

# input_issues without id (assigned id is used when present) and hint level
r6 = run({
    "segments": [{"id": "H1", "section": "body", "src": "Text.", "tgt": "文本。"}],
    "flags": {"term_lock": {"input_issues": [{"kind": "missing_id", "index": 0, "assigned": "S1"}], "violations": []}},
})
assert "- [S1] term_lock · input_issues · missing_id：index=0；assigned=S1" in r6["markdown"]

# invalid structure is rejected
for bad in (
    {"segments": "not a list"},
    {"segments": ["plain string"]},
    {"segments": [], "flags": []},
    {"segments": [], "flags": {"term_lock": []}},
    {"segments": [], "flags": {"parity": "x"}},
    {"segments": [], "glossary": ["x"]},
):
    try:
        run(bad)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError for %r" % (bad,))

print("PASS assemble")
