"""Regression tests for term_lock.py using synthetic (non-official) samples."""
from term_lock import run

good = {
    "glossary": {
        "mass spectrometry": "质谱",
        "catalyst": "催化剂",
        "yield": "产率",
        "kinetics": "动力学",
    },
    "segments": [
        {"id": "T1", "section": "title", "src": "Mass spectrometry of catalyst yield", "tgt": "催化剂产率的质谱研究"},
        {"id": "T2", "section": "abstract", "src": "Mass spectrometry was used to measure catalyst yield.", "tgt": "采用质谱测定催化剂产率。"},
        {"id": "T3", "section": "body", "src": "The catalysts were characterized by mass spectrometry.", "tgt": "通过质谱对催化剂进行了表征。"},
        {"id": "T4", "section": "caption", "src": "Fig. 1. Yield of the catalyst.", "tgt": "图1. 催化剂产率。"},
        {"id": "T5", "section": "conclusion", "src": "The catalyst yield was stable.", "tgt": "催化剂产率保持稳定。"},
        {"id": "T6", "section": "body", "src": "Reaction temperature was 25 °C.", "tgt": "反应温度为 25 °C。"},
    ],
}
r = run(good)
assert r["input_issues"] == []
assert r["violations"] == [], r["violations"]
assert r["conflicts"] == []
assert r["coverage"]["terms_uncovered"] == ["kinetics"]
assert r["coverage"]["terms_used"] == ["mass spectrometry", "catalyst", "yield"]
assert r["coverage"]["confirmed_count"] == 0 and r["coverage"]["hint_count"] == 0
cat = r["term_renderings"]["catalyst"]
assert cat["conflict"] is False
assert cat["renderings"]["催化剂"]["ids"] == ["T1", "T2", "T3", "T4", "T5"]
assert cat["renderings"]["催化剂"]["sections"] == ["title", "abstract", "body", "caption", "conclusion"]
assert r["term_renderings"]["mass spectrometry"]["renderings"]["质谱"]["ids"] == ["T1", "T2", "T3"]
assert r["coverage"]["term_segment_hits"]["kinetics"] == 0

bad = {
    "glossary": {
        "catalyst": "催化剂",
        "yield": "产率",
        "mass spectrometry": "质谱",
        "kinetics": "动力学",
    },
    "variants": {"catalyst": ["触媒"], "yield": ["收率", "得率"]},
    "segments": [
        {"id": "A1", "section": "title", "src": "Catalyst yield by mass spectrometry", "tgt": "质谱法测定的触媒收率"},
        {"id": "A2", "section": "body", "src": "The catalyst was reused.", "tgt": "该催化剂被重复使用。"},
        {"id": "A3", "section": "body", "src": "The catalyst loading was low.", "tgt": "催化剂用量较低。"},
        {"id": "A4", "section": "body", "src": "The yield reached 80%.", "tgt": "产率达到 80%，兼谈收率。"},
        {"id": "A5", "section": "caption", "src": "Fig. 1. Reaction profile.", "tgt": "图1. 产率曲线。"},
        {"id": "A6", "section": "conclusion", "src": "The catalyst was stable.", "tgt": "催化剂保持稳定。"},
        {"id": "A7", "section": "body", "src": "The model was fitted.", "tgt": "进行了动力学建模。"},
        {"id": "A8", "section": "body", "src": "The catalyst was removed by filtration.", "tgt": "通过过滤移除。"},
    ],
}
r = run(bad)
vs = r["violations"]
for v in vs:
    assert set(["id", "section", "term", "expected", "found", "kind", "level"]) <= set(v)
kinds = [v["kind"] for v in vs]
assert kinds.count("missing_expected") == 3, kinds
assert kinds.count("mixed_render") == 1, kinds
assert kinds.count("unexpected_render") == 2, kinds
a1 = {v["term"]: v for v in vs if v["id"] == "A1"}
assert set(a1) == {"catalyst", "yield"}
assert a1["catalyst"]["expected"] == "催化剂" and a1["catalyst"]["found"] == ["触媒"]
assert a1["catalyst"]["section"] == "title"
assert a1["yield"]["expected"] == "产率" and a1["yield"]["found"] == ["收率"]
a4 = [v for v in vs if v["id"] == "A4"]
assert len(a4) == 1 and a4[0]["kind"] == "mixed_render" and a4[0]["found"] == ["收率"]
a5 = [v for v in vs if v["id"] == "A5"]
assert len(a5) == 1 and a5[0]["kind"] == "unexpected_render" and a5[0]["term"] == "yield"
assert a5[0]["level"] == "hint"
a7 = [v for v in vs if v["id"] == "A7"]
assert len(a7) == 1 and a7[0]["term"] == "kinetics" and a7[0]["kind"] == "unexpected_render"
a8 = [v for v in vs if v["id"] == "A8"]
assert len(a8) == 1 and a8[0]["kind"] == "missing_expected" and a8[0]["found"] == []

conf = {c["term"]: c for c in r["conflicts"]}
assert set(conf) == {"catalyst", "yield"}
cat_r = {x["rendering"]: x for x in conf["catalyst"]["renderings"]}
assert cat_r["触媒"]["ids"] == ["A1"] and cat_r["触媒"]["sections"] == ["title"]
assert cat_r["催化剂"]["ids"] == ["A2", "A3", "A6"]
assert cat_r["催化剂"]["sections"] == ["body", "conclusion"]
yld_r = {x["rendering"]: x for x in conf["yield"]["renderings"]}
assert yld_r["收率"]["ids"] == ["A1"] and yld_r["产率"]["ids"] == ["A4"]
assert set(conf["catalyst"]["sections"]) == {"title", "body", "conclusion"}
assert r["term_renderings"]["catalyst"]["conflict"] is True
assert r["term_renderings"]["mass spectrometry"]["conflict"] is False
assert r["coverage"]["terms_uncovered"] == ["kinetics"]
assert "A8" in r["coverage"]["segments_with_violations"]

wb = {
    "glossary": {"catalyst": "催化剂"},
    "segments": [{"id": "W1", "section": "body", "src": "The catalytic activity was high.", "tgt": "催化活性很高。"}],
}
r = run(wb)
assert r["violations"] == [] and r["coverage"]["terms_uncovered"] == ["catalyst"]

pl = {
    "glossary": {"catalyst": "催化剂"},
    "segments": [{"id": "P1", "section": "body", "src": "Two CATALYSTS were tested.", "tgt": "测试了两种催化剂。"}],
}
r = run(pl)
assert r["violations"] == [] and r["coverage"]["terms_used"] == ["catalyst"]

mi = {
    "glossary": {},
    "segments": [
        {"section": "body", "src": "x", "tgt": "y"},
        {"id": "D", "section": "body", "src": "a", "tgt": "b"},
        {"id": "D", "section": "body", "src": "c", "tgt": "d"},
    ],
}
r = run(mi)
assert any(i["kind"] == "missing_id" for i in r["input_issues"])
assert any(i["kind"] == "duplicate_id" for i in r["input_issues"])
assert any(i["kind"] == "missing_id" and i["assigned"] == "S1" for i in r["input_issues"])

eg = {
    "glossary": {"catalyst": ""},
    "segments": [{"id": "E1", "section": "body", "src": "catalyst", "tgt": "催化剂"}],
}
r = run(eg)
assert any(i["kind"] == "empty_glossary_translation" for i in r["input_issues"])
assert r["violations"] == []

dv = {
    "glossary": {"catalyst": {"zh": "催化剂", "variants": ["触媒"]}},
    "segments": [{"id": "V1", "section": "body", "src": "catalyst", "tgt": "触媒"}],
}
r = run(dv)
assert r["violations"][0]["kind"] == "missing_expected" and r["violations"][0]["found"] == ["触媒"]
assert r["conflicts"] == []

print("PASS term_lock")
